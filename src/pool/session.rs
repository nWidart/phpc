//! An opaque session belongs to one generation of one worker. The caller
//! keeps the handle alongside its cookie jar, never keyed by an untrusted
//! cookie value inside the pool.
use super::{Pending, Pool, Queue, broken, validate_frame};
use std::io;
use std::sync::atomic::{AtomicU8, Ordering};
use std::sync::{Arc, Weak};

const IDLE: u8 = 0;
const BUSY: u8 = 1;
const LOST: u8 = 2;

struct Owner {
    index: usize,
    generation: Weak<Queue>,
    state: Arc<AtomicU8>,
}

/// An unassigned handle is bound only on successful admission. Keep this
/// handle until the application's session ends, including cookie rotations.
/// A lost response invalidates the handle. Never retry ambiguous requests.
#[derive(Default)]
pub struct Session(Option<Owner>);

impl Session {
    /// The original worker index, even if the generation has since exited.
    pub fn worker(&self) -> Option<usize> {
        self.0.as_ref().map(|owner| owner.index)
    }
}

pub(super) struct Lease {
    state: Arc<AtomicU8>,
    outcome: u8,
}

impl Lease {
    fn new(state: &Arc<AtomicU8>) -> Self {
        state.store(BUSY, Ordering::Release);
        Self {
            state: state.clone(),
            outcome: LOST,
        }
    }

    pub(super) fn complete(mut self) {
        self.outcome = IDLE;
    }
}

impl Drop for Lease {
    fn drop(&mut self) {
        // Publish exactly once. A dropped or failed
        // ticket leaves the cookie state unknown, even if PHP responded.
        self.state.store(self.outcome, Ordering::Release);
    }
}

impl Pool {
    /// Admit one frame without waiting for capacity. New sessions prefer
    /// the least loaded available worker, rotating ties. Existing sessions
    /// never spill to a peer. WouldBlock means no admission, including when
    /// a previous ticket hasn't been consumed. BrokenPipe means the owner
    /// or the session state was lost.
    pub fn try_schedule(&self, session: &mut Session, frame: Vec<u8>) -> io::Result<Pending> {
        validate_frame(&frame)?;
        let mut frame = Some(frame);
        if let Some(owner) = &session.0 {
            let slot = self.workers.get(owner.index).ok_or_else(broken)?;
            let worker = slot.try_read().map_err(|_| io::ErrorKind::WouldBlock)?;
            if !owner.generation.ptr_eq(&Arc::downgrade(&worker.queue)) {
                return Err(broken());
            }
            match owner.state.load(Ordering::Acquire) {
                IDLE => {}
                BUSY => return Err(io::ErrorKind::WouldBlock.into()),
                _ => return Err(broken()),
            }
            let mut ticket = self.admit(&worker.queue, &mut frame)?;
            ticket.lease = Some(Lease::new(&owner.state));
            return Ok(ticket);
        }

        // Load is a hint. Recheck capacity under the queue lock at admission.
        let count = self.workers.len();
        let start = self.cursor.fetch_add(1, Ordering::Relaxed) % count;
        let mut candidates = Vec::with_capacity(count);
        let mut busy = false;
        for offset in 0..count {
            let index = (start + offset) % count;
            let Ok(worker) = self.workers[index].try_read() else {
                busy = true;
                continue;
            };
            let state = worker.queue.state.lock().unwrap();
            if !state.closing {
                let load = state.active + state.waiting.len();
                if load < self.capacity() {
                    candidates.push((load, index));
                } else {
                    busy = true;
                }
            }
        }
        candidates.sort_by_key(|&(load, _)| load);
        for (_, index) in candidates {
            let Ok(worker) = self.workers[index].try_read() else {
                busy = true;
                continue;
            };
            match self.admit(&worker.queue, &mut frame) {
                Ok(mut ticket) => {
                    let state = Arc::new(AtomicU8::new(BUSY));
                    ticket.lease = Some(Lease::new(&state));
                    session.0 = Some(Owner {
                        index,
                        generation: Arc::downgrade(&worker.queue),
                        state,
                    });
                    return Ok(ticket);
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => busy = true,
                Err(e) if e.kind() == io::ErrorKind::BrokenPipe => {}
                Err(e) => return Err(e),
            }
        }
        Err(if busy {
            io::ErrorKind::WouldBlock.into()
        } else {
            broken()
        })
    }
}

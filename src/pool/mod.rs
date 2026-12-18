//! Bounded pool of trusted, ordered HTTP/1.1 fixture workers. Each process
//! gets an independent connected loopback stream on stdin and stdout.
//! No public listener. One caller-supplied frame must yield one response.
//! A failed stream is retired, never restarted or replayed behind the caller.
mod adaptive;
mod protocol;
mod session;
pub use adaptive::AdaptiveDeadline;
pub use session::Session;
use std::sync::atomic::AtomicUsize;

use std::collections::VecDeque;
use std::io::{self, BufReader, Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::os::fd::OwnedFd;
use std::os::unix::process::CommandExt;
use std::process::{Child, Command};
use std::sync::mpsc::{self, Receiver, SyncSender};
use std::sync::{Arc, Condvar, Mutex, RwLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

#[derive(Clone, Copy)]
pub struct Limits {
    pub workers: usize,
    /// Maximum unanswered frames on a worker's socket.
    pub window: usize,
    /// Additional outstanding requests allowed per worker.
    pub queue: usize,
    pub timeout: Duration,
}

pub struct Response {
    pub status: u16,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
    /// Admission to beginning the socket write.
    pub queued: Duration,
    /// Admission to complete frame, including queueing.
    pub elapsed: Duration,
}

// Channel disconnection means an indeterminate failure. Only the writer
// can certify expiry without sending bytes.
enum Outcome {
    Received(Response),
    Expired,
}

pub struct Pending {
    result: Receiver<Outcome>,
    submitted: Instant,
    lease: Option<session::Lease>,
}

impl Pending {
    /// Admission timestamp on the same clock used for Response::elapsed.
    pub fn submitted(&self) -> Instant {
        self.submitted
    }

    fn received(&mut self, outcome: Outcome) -> io::Result<Response> {
        if let Some(lease) = self.lease.take() {
            lease.complete();
        }
        match outcome {
            Outcome::Received(response) => Ok(response),
            Outcome::Expired => Err(io::ErrorKind::TimedOut.into()),
        }
    }

    /// TimedOut certifies that the dispatch deadline passed before writing.
    /// BrokenPipe is ambiguous and must never trigger automatic replay.
    pub fn wait(mut self) -> io::Result<Response> {
        let response = self.result.recv().map_err(|_| broken())?;
        self.received(response)
    }

    /// Take a ready response once. None leaves the ticket outstanding.
    /// Discard this ticket after a response or an error.
    pub fn try_wait(&mut self) -> io::Result<Option<Response>> {
        match self.result.try_recv() {
            Ok(response) => self.received(response).map(Some),
            Err(mpsc::TryRecvError::Empty) => Ok(None),
            Err(mpsc::TryRecvError::Disconnected) => {
                self.lease.take();
                Err(broken())
            }
        }
    }
}

struct Job {
    frame: Vec<u8>,
    submitted: Instant,
    deadline: Option<Instant>,
    reply: SyncSender<Outcome>,
}

#[derive(Default)]
struct State {
    waiting: VecDeque<Job>,
    active: usize,
    closing: bool,
    cancelled: bool,
}

#[derive(Default)]
struct Queue {
    state: Mutex<State>,
    ready: Condvar,
}

impl Queue {
    fn close(&self, cancel: bool) {
        let mut state = self.state.lock().unwrap();
        state.closing = true;
        if cancel {
            state.cancelled = true;
            state.waiting.clear();
        }
        self.ready.notify_one();
    }

    fn next(&self, window: usize) -> Option<Job> {
        let mut state = self.state.lock().unwrap();
        loop {
            if state.active < window
                && let Some(job) = state.waiting.pop_front()
            {
                state.active += 1;
                return Some(job);
            }
            // An occupied socket may outlive several queue deadlines.
            // Expire even non-head jobs without disturbing FIFO order.
            let now = Instant::now();
            let mut wake: Option<Instant> = None;
            state.waiting.retain(|job| {
                if let Some(deadline) = job.deadline {
                    if deadline <= now {
                        // Each ticket has one reserved response slot.
                        let _ = job.reply.send(Outcome::Expired);
                        return false;
                    }
                    wake = Some(wake.map_or(deadline, |t| t.min(deadline)));
                }
                true
            });
            if state.closing && state.waiting.is_empty() {
                return None;
            }
            state = match wake {
                Some(t) => {
                    self.ready
                        .wait_timeout(state, t.saturating_duration_since(Instant::now()))
                        .unwrap()
                        .0
                }
                None => self.ready.wait(state).unwrap(),
            };
        }
    }
}

struct Worker {
    queue: Arc<Queue>,
    socket: TcpStream,
    task: Option<JoinHandle<io::Result<()>>>,
}

impl Worker {
    fn spawn(index: usize, limits: Limits, mut cmd: Command) -> io::Result<Self> {
        let (socket, peer) = connected()?;
        cmd.process_group(0)
            .stdin(OwnedFd::from(peer.try_clone()?))
            .stdout(OwnedFd::from(peer));
        let queue = Arc::new(Queue::default());
        let jobs = Arc::clone(&queue);
        let cancel = socket.try_clone()?;
        socket.set_write_timeout(Some(limits.timeout))?;
        let mut process = Process(Some(cmd.spawn()?));
        // The thread owns the process guard even on an early I/O error.
        let task = thread::Builder::new()
            .name(format!("phpc-worker-{index}"))
            .spawn(move || {
                let result = exchange(socket, &jobs, limits);
                if result.is_err() {
                    jobs.close(true);
                }
                result?;
                if jobs.state.lock().unwrap().cancelled {
                    return Err(broken());
                }
                process.finish(limits.timeout)
            })?;
        Ok(Self {
            queue,
            socket: cancel,
            task: Some(task),
        })
    }

    fn join(&mut self) -> io::Result<()> {
        self.task
            .take()
            .ok_or_else(broken)?
            .join()
            .unwrap_or_else(|_| Err(broken()))
    }
}

pub struct Pool {
    identity: Arc<()>,
    cursor: AtomicUsize,
    workers: Vec<RwLock<Worker>>,
    limits: Limits,
}

fn broken() -> io::Error {
    io::Error::new(io::ErrorKind::BrokenPipe, "worker unavailable")
}

fn validate_frame(frame: &[u8]) -> io::Result<()> {
    if frame.is_empty() || frame.len() > 16384 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "invalid frame size",
        ));
    }
    Ok(())
}

impl Pool {
    /// Configure an independent child per index. The pool owns stdin/stdout
    /// and the process group. The caller configures environment and stderr.
    pub fn spawn(limits: Limits, mut command: impl FnMut(usize) -> Command) -> io::Result<Self> {
        if !(1..=32).contains(&limits.workers)
            || !(1..=8).contains(&limits.window)
            || limits.queue > 64
            || limits.timeout.is_zero()
            || limits.timeout > Duration::from_secs(120)
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid pool limits",
            ));
        }
        let mut pool = Self {
            workers: Vec::new(),
            identity: Arc::new(()),
            cursor: AtomicUsize::new(0),
            limits,
        };
        for index in 0..limits.workers {
            pool.workers
                .push(RwLock::new(Worker::spawn(index, limits, command(index))?));
        }
        Ok(pool)
    }

    /// The caller selects a stable worker for stateful traffic. Admission
    /// never waits for space. WouldBlock means no bytes have been sent.
    pub fn try_submit(&self, index: usize, frame: Vec<u8>) -> io::Result<Pending> {
        self.submit(index, frame, None)
    }

    /// As try_submit, with a latest allowed start for the socket write.
    pub fn try_submit_until(
        &self,
        index: usize,
        frame: Vec<u8>,
        deadline: Instant,
    ) -> io::Result<Pending> {
        self.submit(index, frame, Some(deadline))
    }

    fn submit(
        &self,
        index: usize,
        mut frame: Vec<u8>,
        deadline: Option<Instant>,
    ) -> io::Result<Pending> {
        let worker = self
            .workers
            .get(index)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "worker index"))?;
        validate_frame(&frame)?;
        // Don't wait behind a draining generation. Other slots remain live.
        let worker = worker.try_read().map_err(|_| io::ErrorKind::WouldBlock)?;
        self.admit(&worker.queue, &mut frame, deadline)
    }

    fn capacity(&self) -> usize {
        self.limits.window + self.limits.queue
    }

    fn admit(
        &self,
        queue: &Queue,
        frame: &mut Vec<u8>,
        deadline: Option<Instant>,
    ) -> io::Result<Pending> {
        let mut state = queue.state.lock().unwrap();
        if state.closing {
            return Err(broken());
        }
        let submitted = Instant::now();
        if deadline.is_some_and(|t| t <= submitted) {
            return Err(io::ErrorKind::TimedOut.into());
        }
        if state.waiting.len() + state.active >= self.capacity() {
            return Err(io::ErrorKind::WouldBlock.into());
        }
        let (reply, result) = mpsc::sync_channel(1);
        state.waiting.push_back(Job {
            frame: std::mem::take(frame),
            deadline,
            submitted,
            reply,
        });
        queue.ready.notify_one();
        Ok(Pending {
            result,
            submitted,
            lease: None,
        })
    }

    /// Drain and reap one generation before spawning the next at the same
    /// index. Only recycle at an application boundary where losing all
    /// process-local state is safe. Unread tickets keep their original result.
    ///
    /// A concurrent submission or recycle can cause WouldBlock before drain.
    /// Submissions to this slot during drain also return WouldBlock.
    /// An exit or spawn failure stops here with the slot closed. Calling
    /// recycle again explicitly starts a replacement without replaying work.
    /// Success means the child was spawned, not that it has finished booting.
    pub fn recycle(&self, index: usize, command: Command) -> io::Result<()> {
        let worker = self
            .workers
            .get(index)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "worker index"))?;
        let mut worker = worker.try_write().map_err(|_| io::ErrorKind::WouldBlock)?;
        if worker.task.is_some() {
            worker.queue.close(false);
            worker.join()?;
        }
        *worker = Worker::spawn(index, self.limits, command)?;
        Ok(())
    }

    /// Stop admission, drain accepted jobs and require a clean EOF and exit.
    pub fn finish(mut self) -> io::Result<()> {
        for slot in &mut self.workers {
            let worker = slot.get_mut().unwrap_or_else(|e| e.into_inner());
            worker.queue.close(false);
        }
        let mut result = Ok(());
        for slot in &mut self.workers {
            let worker = slot.get_mut().unwrap_or_else(|e| e.into_inner());
            result = result.and(worker.join());
        }
        result
    }
}

impl Drop for Pool {
    fn drop(&mut self) {
        for slot in &mut self.workers {
            let worker = slot.get_mut().unwrap_or_else(|e| e.into_inner());
            worker.queue.close(true);
            let _ = worker.socket.shutdown(Shutdown::Both);
        }
        for slot in &mut self.workers {
            let worker = slot.get_mut().unwrap_or_else(|e| e.into_inner());
            if let Some(task) = worker.task.take() {
                let _ = task.join();
            }
        }
    }
}

fn connected() -> io::Result<(TcpStream, TcpStream)> {
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    let socket = TcpStream::connect(listener.local_addr()?)?;
    let (peer, address) = listener.accept()?;
    if address != socket.local_addr()? {
        return Err(broken());
    }
    socket.set_nodelay(true)?;
    peer.set_nodelay(true)?;
    Ok((socket, peer))
}

// Keep the write side live even while waiting for the first response.
// A single reader owns the ordered stream and restores one credit per
// complete response, including when a caller abandoned its ticket.
fn exchange(socket: TcpStream, queue: &Queue, limits: Limits) -> io::Result<()> {
    let mut output = socket.try_clone()?;
    let mut input = BufReader::new(socket);
    let (sent, replies) = mpsc::sync_channel(limits.window);
    thread::scope(|scope| -> io::Result<()> {
        let writer = thread::Builder::new().spawn_scoped(scope, move || -> io::Result<()> {
            while let Some(job) = queue.next(limits.window) {
                let start = Instant::now();
                if job.deadline.is_some_and(|t| start >= t) {
                    queue.state.lock().unwrap().active -= 1;
                    let _ = job.reply.send(Outcome::Expired);
                    continue;
                }
                output.write_all(&job.frame)?;
                sent.send((job, start)).map_err(|_| broken())?;
            }
            Ok(())
        })?;
        let read = (|| -> io::Result<()> {
            for (job, start) in replies {
                let mut response = protocol::read(&mut input, start + limits.timeout)?;
                response.queued = start - job.submitted;
                response.elapsed = job.submitted.elapsed();
                queue.state.lock().unwrap().active -= 1;
                queue.ready.notify_one();
                let _ = job.reply.send(Outcome::Received(response));
            }
            Ok(())
        })();
        if read.is_err() {
            queue.close(true);
            let _ = input.get_ref().shutdown(Shutdown::Both);
        }
        writer.join().map_err(|_| broken())??;
        read
    })?;
    input.get_ref().shutdown(Shutdown::Write)?;
    input.get_ref().set_read_timeout(Some(limits.timeout))?;
    if input.read(&mut [0])? != 0 {
        return Err(io::Error::other("unexpected trailing response"));
    }
    Ok(())
}

// The standalone launcher itself spawns PHP. On failure stop the entire
// private process group before reaping its leader, never just the launcher.
struct Process(Option<Child>);
impl Process {
    fn finish(&mut self, timeout: Duration) -> io::Result<()> {
        let deadline = Instant::now() + timeout;
        loop {
            if let Some(status) = self.0.as_mut().unwrap().try_wait()? {
                self.0.take();
                return if status.success() {
                    Ok(())
                } else {
                    Err(io::Error::other(format!("worker {status}")))
                };
            }
            if Instant::now() >= deadline {
                return Err(io::ErrorKind::TimedOut.into());
            }
            thread::sleep(Duration::from_millis(2));
        }
    }
}
impl Drop for Process {
    fn drop(&mut self) {
        if let Some(child) = &mut self.0 {
            // SAFETY: this unreaped child is the leader of the private group
            // created with process_group(0). Its PID cannot yet be reused.
            unsafe {
                libc::kill(-(child.id() as i32), libc::SIGKILL);
            }
            let _ = child.wait();
        }
    }
}

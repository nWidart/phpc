//! One channel per NTS process. Only the supervisor owns child handles, even
//! while an HTTP response stream has exclusive use of a channel.
use crate::Config;
use crate::worker::{Channel, Worker};
use futures_util::future::try_join_all;
use std::io;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio::sync::{OwnedSemaphorePermit, Semaphore};
use tokio::time::{Instant, sleep, timeout, timeout_at};

pub struct Pool {
    path: PathBuf,
    site: bool,
    max_requests: Option<u64>,
    timeout: Duration,
    slots: Mutex<Vec<Option<Worker>>>,
    admission: Arc<Semaphore>,
    idle: Semaphore,
}

impl Pool {
    pub async fn start(config: &Config) -> io::Result<Arc<Self>> {
        let count = config.workers;
        let starts = (0..count).map(|_| Worker::start(&config.worker, config.site.is_some()));
        let mut workers = timeout(config.timeout, try_join_all(starts))
            .await
            .map_err(|_| io::Error::other("worker readiness timed out"))?
            .map_err(|e| io::Error::other(format!("start worker: {e}")))?;
        if !workers.iter_mut().all(Worker::healthy) {
            return Err(io::Error::other("start worker: exited during pool startup"));
        }
        Ok(Arc::new(Self {
            path: config.worker.clone(),
            site: config.site.is_some(),
            max_requests: config.site.as_ref().and_then(|s| s.max_requests),
            timeout: config.timeout,
            slots: Mutex::new(workers.into_iter().map(Some).collect()),
            admission: Arc::new(Semaphore::new(count + config.queue)),
            idle: Semaphore::new(count),
        }))
    }

    // The first permit bounds all outstanding requests. The second waits in
    // FIFO order for any idle channel. Cancellation drops both reservations.
    pub async fn acquire(self: &Arc<Self>, deadline: Instant) -> Option<(Lease, Channel)> {
        let permit = self.admission.clone().try_acquire_owned().ok()?;
        loop {
            let idle = timeout_at(deadline, self.idle.acquire()).await.ok()?.ok()?;
            // Tokio may poll a ready future even after its timeout elapsed.
            if Instant::now() >= deadline || self.idle.is_closed() {
                return None;
            }
            let mut slots = self.slots.lock().unwrap();
            let (index, slot) = slots
                .iter_mut()
                .enumerate()
                .find(|(_, slot)| slot.as_ref().is_some_and(|w| w.idle.is_some()))
                .expect("one idle channel per permit");
            idle.forget();
            let worker = slot.as_mut().unwrap();
            if !worker.healthy() {
                self.retire(index, slot);
                continue;
            }
            let channel = worker.idle.take().unwrap();
            return Some((
                Lease {
                    pool: self.clone(),
                    index,
                    _permit: permit,
                    complete: false,
                },
                channel,
            ));
        }
    }

    pub async fn monitor(self: &Arc<Self>) {
        loop {
            sleep(Duration::from_millis(250)).await;
            self.healthy();
        }
    }

    // Inspect busy processes too, but never read their channels. A reserved
    // idle permit belongs to a waiter, which rechecks before dispatch.
    pub fn healthy(self: &Arc<Self>) -> bool {
        let mut healthy = true;
        for (index, slot) in self.slots.lock().unwrap().iter_mut().enumerate() {
            if let Some(worker) = slot {
                if worker.healthy() {
                    continue;
                }
                if worker.idle.is_some()
                    && let Ok(idle) = self.idle.try_acquire()
                {
                    idle.forget();
                    self.retire(index, slot);
                }
            }
            healthy = false;
        }
        healthy
    }

    fn retire(self: &Arc<Self>, index: usize, slot: &mut Option<Worker>) {
        // Reap before starting a replacement. Even a process that repeatedly
        // sends READY and exits cannot trigger an unbounded fork loop.
        *slot = None;
        if self.idle.is_closed() {
            return;
        }
        eprintln!(
            "phpc: retiring worker {}, scheduling replacement",
            index + 1
        );
        let pool = self.clone();
        tokio::spawn(async move {
            let mut delay = Duration::from_millis(250);
            loop {
                sleep(delay).await;
                if pool.idle.is_closed() {
                    return;
                }
                match timeout(pool.timeout, Worker::start(&pool.path, pool.site)).await {
                    Ok(Ok(worker)) => {
                        pool.slots.lock().unwrap()[index] = Some(worker);
                        pool.idle.add_permits(1);
                        return;
                    }
                    Ok(Err(e)) => eprintln!("phpc: restart worker {}: {e}", index + 1),
                    Err(_) => eprintln!("phpc: restart worker {} timed out", index + 1),
                }
                delay = (delay * 2).min(Duration::from_secs(5));
            }
        });
    }

    pub fn close(&self) {
        self.admission.close();
        self.idle.close();
    }
}

pub struct Lease {
    pool: Arc<Pool>,
    index: usize,
    _permit: OwnedSemaphorePermit,
    complete: bool,
}

impl Lease {
    pub fn complete(mut self, channel: Channel) {
        // Retire through the same bounded replacement path as a failed
        // worker, but only after its final response has been verified.
        if self.pool.max_requests == Some(channel.id) {
            return;
        }
        self.pool.slots.lock().unwrap()[self.index]
            .as_mut()
            .unwrap()
            .idle = Some(channel);
        self.complete = true;
        self.pool.idle.add_permits(1);
    }
}

impl Drop for Lease {
    fn drop(&mut self) {
        // Timeout, disconnect, malformed frame or crash. Only a verified
        // RESPONSE_END can release a channel for another request.
        if !self.complete {
            self.pool
                .retire(self.index, &mut self.pool.slots.lock().unwrap()[self.index]);
        }
    }
}

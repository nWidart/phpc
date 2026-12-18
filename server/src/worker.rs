use crate::protocol::{self, READY, RESPONSE_DATA, RESPONSE_END};
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::net::UnixStream as Socket;
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use tokio::net::UnixStream;
use tokio::sync::OwnedMutexGuard;

pub struct Worker {
    child: Child,
    socket: UnixStream,
    id: u64,
}

impl Worker {
    pub async fn start(path: &Path) -> io::Result<Self> {
        let (parent, child) = Socket::pair()?;
        parent.set_nonblocking(true)?;
        let socket = UnixStream::from_std(parent)?;
        let fd = child.as_raw_fd();
        if fd < 3 {
            return Err(io::Error::other("worker socket overlaps standard streams"));
        }
        let mut command = Command::new(path);
        command
            .arg("--phpc-worker")
            .env("PHPC_WORKER_FD", fd.to_string())
            .stdin(Stdio::null());
        // Both socketpair ends, the listener and accepted sockets are CLOEXEC.
        // Change just this end, after fork. Only async-signal-safe calls here.
        unsafe {
            command.pre_exec(move || {
                if libc::fcntl(fd, libc::F_SETFD, 0) < 0 {
                    return Err(io::Error::last_os_error());
                }
                Ok(())
            });
        }
        let mut worker = Self {
            child: command.spawn()?,
            socket,
            id: 0,
        };
        drop(child);
        protocol::receive(&mut worker.socket, 0, &[READY]).await?;
        if !worker.is_idle()? {
            return Err(protocol::invalid());
        }
        Ok(worker)
    }

    // An idle peer owes us neither bytes nor EOF. Retire it before
    // dispatch if it has exited or queued an unsolicited response.
    fn is_idle(&mut self) -> io::Result<bool> {
        Ok(self.child.try_wait()?.is_none()
            && matches!(self.socket.try_read(&mut [0]), Err(e) if e.kind() == io::ErrorKind::WouldBlock))
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

// Taking the worker out of its slot makes cancellation fail closed. Only
// a valid END for this request can put it back for the next client.
pub struct Exchange {
    slot: OwnedMutexGuard<Option<Worker>>,
    worker: Worker,
    remaining: u64,
    expected: Option<u64>,
}

impl Exchange {
    pub async fn begin(
        mut slot: OwnedMutexGuard<Option<Worker>>,
        path: &Path,
        limit: u64,
    ) -> io::Result<Self> {
        let mut worker = match slot.take() {
            Some(mut worker) => {
                if worker.is_idle()? {
                    worker
                } else {
                    drop(worker);
                    Worker::start(path).await?
                }
            }
            None => Worker::start(path).await?,
        };
        worker.id = worker.id.checked_add(1).ok_or_else(protocol::invalid)?;
        Ok(Self {
            slot,
            worker,
            remaining: limit,
            expected: None,
        })
    }

    pub async fn send(&mut self, kind: u8, data: &[u8]) -> io::Result<()> {
        protocol::send(&mut self.worker.socket, self.worker.id, kind, data).await
    }

    pub async fn response(&mut self, head_only: bool) -> io::Result<protocol::ResponseHead> {
        let (_, data) = protocol::receive(
            &mut self.worker.socket,
            self.worker.id,
            &[protocol::RESPONSE],
        )
        .await?;
        let head = protocol::response(&data)?;
        if matches!(head.status.as_u16(), 204 | 205 | 304) {
            self.expected = Some(0);
        } else if !head_only {
            if head.length.is_some_and(|len| len > self.remaining) {
                return Err(protocol::invalid());
            }
            self.expected = head.length;
        }
        Ok(head)
    }

    pub async fn next(mut self) -> io::Result<Option<(Vec<u8>, Self)>> {
        let (kind, data) = protocol::receive(
            &mut self.worker.socket,
            self.worker.id,
            &[RESPONSE_DATA, RESPONSE_END],
        )
        .await?;
        if kind == RESPONSE_END {
            if self.expected.is_some_and(|left| left != 0) {
                return Err(protocol::invalid());
            }
            *self.slot = Some(self.worker);
            return Ok(None);
        }
        let n = data.len() as u64;
        self.remaining = self
            .remaining
            .checked_sub(n)
            .ok_or_else(protocol::invalid)?;
        if let Some(left) = &mut self.expected {
            *left = left.checked_sub(n).ok_or_else(protocol::invalid)?;
        }
        Ok(Some((data, self)))
    }
}

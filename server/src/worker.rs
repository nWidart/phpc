use crate::pool::Lease;
use crate::protocol::{self, READY, RESPONSE_DATA, RESPONSE_END};
use std::fs::Permissions;
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::UnixStream as Socket;
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use tokio::net::UnixStream;

pub struct Worker {
    child: Child,
    // Removed after Drop kills and waits for the child, including when
    // PHP could not run its multipart request shutdown handler.
    _uploads: Option<tempfile::TempDir>,
    pub idle: Option<Channel>,
}

pub struct Channel {
    socket: UnixStream,
    pub(super) id: u64,
}

impl Worker {
    pub async fn start(path: &Path, site: bool) -> io::Result<Self> {
        let (parent, child) = Socket::pair()?;
        parent.set_nonblocking(true)?;
        let mut socket = UnixStream::from_std(parent)?;
        let fd = child.as_raw_fd();
        if fd < 3 {
            return Err(io::Error::other("worker socket overlaps standard streams"));
        }
        let mut command = Command::new(path);
        let uploads = if site {
            let dir = tempfile::Builder::new()
                .prefix("phpc-uploads-")
                .permissions(Permissions::from_mode(0o700))
                .tempdir()?;
            command.env("PHPC_UPLOAD_DIR", dir.path());
            Some(dir)
        } else {
            None
        };
        command
            // Ctrl-C targets the foreground process group. Only the
            // supervisor should receive it while requests drain.
            .process_group(0)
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
            _uploads: uploads,
            idle: None,
        };
        drop(child);
        protocol::receive(&mut socket, 0, &[READY]).await?;
        worker.idle = Some(Channel { socket, id: 0 });
        if !worker.healthy() {
            return Err(protocol::invalid());
        }
        Ok(worker)
    }

    // An idle peer owes us neither bytes nor EOF. Retire it before
    // dispatch if it has exited or queued an unsolicited response.
    pub fn healthy(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
            && self.idle.as_ref().is_none_or(|channel| {
                matches!(channel.socket.try_read(&mut [0]), Err(e) if e.kind() == io::ErrorKind::WouldBlock)
            })
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

pub struct Exchange {
    lease: Lease,
    worker: Channel,
    remaining: u64,
    expected: Option<u64>,
}

impl Exchange {
    pub fn begin(lease: Lease, mut worker: Channel, limit: u64) -> io::Result<Self> {
        worker.id = worker.id.checked_add(1).ok_or_else(protocol::invalid)?;
        Ok(Self {
            lease,
            worker,
            remaining: limit,
            expected: None,
        })
    }

    pub async fn send(&mut self, kind: u8, data: &[u8]) -> io::Result<()> {
        protocol::send(&mut self.worker.socket, self.worker.id, kind, data).await
    }

    // The stream is half-duplex. Before REQUEST_END both unsolicited
    // response bytes and EOF are fatal, even during a stalled upload.
    pub async fn upload_failure(&self) -> io::Error {
        loop {
            if let Err(e) = self.worker.socket.readable().await {
                return e;
            }
            match self.worker.socket.try_read(&mut [0]) {
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => continue,
                Err(e) => return e,
                _ => return protocol::invalid(),
            }
        }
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
            self.lease.complete(self.worker);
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

//! Local readiness probes never enter HTTP or consume a worker.
use std::collections::hash_map::DefaultHasher;
use std::fs;
use std::hash::{Hash, Hasher};
use std::io;
use std::net::SocketAddr;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::time::Duration;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{UnixListener, UnixStream};
use tokio::time::timeout;

fn uid() -> u32 {
    unsafe { libc::geteuid() }
}

fn name(executable: &Path, bind: SocketAddr) -> io::Result<PathBuf> {
    let file = fs::metadata(executable)?;
    let mut hash = DefaultHasher::new();
    (file.dev(), file.ino(), bind).hash(&mut hash);
    let id = hash.finish();
    // An abstract address works on a read-only Linux root filesystem.
    #[cfg(target_os = "linux")]
    return Ok(format!("\0phpc-{}-{id:x}", uid()).into());

    #[cfg(not(target_os = "linux"))]
    {
        use std::os::unix::fs::DirBuilderExt;
        let dir = PathBuf::from(format!("/tmp/phpc-{}", uid()));
        if let Err(e) = fs::DirBuilder::new().mode(0o700).create(&dir)
            && e.kind() != io::ErrorKind::AlreadyExists
        {
            return Err(e);
        }
        let info = dir.symlink_metadata()?;
        if !info.is_dir() || info.uid() != uid() || info.mode() & 0o077 != 0 {
            return Err(io::Error::other("unsafe control socket directory"));
        }
        Ok(dir.join(format!("{id:x}.sock")))
    }
}

pub struct Control(UnixListener);

impl Control {
    // Bind only after reserving the TCP address, so no live instance can
    // own a stale pathname for this executable and address.
    pub fn bind(executable: &Path, address: SocketAddr) -> io::Result<Self> {
        let path = name(executable, address)?;
        #[cfg(not(target_os = "linux"))]
        {
            use std::os::unix::fs::FileTypeExt;
            if path
                .symlink_metadata()
                .is_ok_and(|m| m.file_type().is_socket())
            {
                fs::remove_file(&path)?;
            }
        }
        UnixListener::bind(path).map(Self)
    }

    pub async fn serve(&self, ready: impl Fn() -> bool) {
        loop {
            match self.0.accept().await {
                Ok((mut stream, _)) => {
                    if stream.peer_cred().is_ok_and(|peer| peer.uid() == uid()) {
                        let _ = stream.write_u8(u8::from(ready())).await;
                    }
                }
                Err(e) => {
                    eprintln!("phpc: control socket: {e}");
                    tokio::time::sleep(Duration::from_millis(100)).await;
                }
            }
        }
    }
}

#[cfg(not(target_os = "linux"))]
impl Drop for Control {
    fn drop(&mut self) {
        if let Ok(addr) = self.0.local_addr()
            && let Some(path) = addr.as_pathname()
        {
            let _ = fs::remove_file(path);
        }
    }
}

pub async fn check(executable: &Path, address: SocketAddr) -> io::Result<()> {
    timeout(Duration::from_secs(2), async {
        let mut socket = UnixStream::connect(name(executable, address)?).await?;
        if socket.peer_cred()?.uid() != uid() || socket.read_u8().await? != 1 {
            return Err(io::Error::other("server is not ready"));
        }
        Ok(())
    })
    .await?
}

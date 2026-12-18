//! C entry points for the supervisor. See include/phpc_server.h and README.md.
mod assets;
mod http;
mod protocol;
mod site;
mod worker;

use std::ffi::{CStr, OsStr, c_char};
use std::io;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::os::unix::ffi::OsStrExt;
use std::path::PathBuf;
use std::sync::mpsc;
use std::thread;
use std::time::Duration;
use tokio::sync::oneshot;

#[repr(C)]
pub struct ServerConfig {
    worker_path: *const c_char,
    address: *const c_char,
    port: u16,
    timeout_ms: u32,
    request_bytes: u64,
    response_bytes: u64,
}

const REQUEST_BYTES: u64 = 8 << 20;
const RESPONSE_BYTES: u64 = 64 << 20;
const TIMEOUT_MS: u64 = 30_000;

struct Config {
    assets: assets::Manifest,
    worker: PathBuf,
    bind: SocketAddr,
    timeout: Duration,
    request_bytes: u64,
    response_bytes: u64,
}

impl ServerConfig {
    // SAFETY: the caller guarantees both non-null pointers are C strings.
    unsafe fn copy(&self) -> io::Result<Config> {
        if self.worker_path.is_null() {
            return Err(io::Error::other("missing worker executable"));
        }
        let path = unsafe { CStr::from_ptr(self.worker_path) };
        let ip = if self.address.is_null() {
            IpAddr::V4(Ipv4Addr::LOCALHOST)
        } else {
            unsafe { CStr::from_ptr(self.address) }
                .to_str()
                .ok()
                .and_then(|s| s.parse().ok())
                .ok_or_else(|| io::Error::other("expected a numeric IP address"))?
        };
        Ok(Config {
            assets: assets::Manifest::default(),
            worker: OsStr::from_bytes(path.to_bytes()).into(),
            bind: SocketAddr::new(ip, self.port),
            timeout: Duration::from_millis(if self.timeout_ms == 0 {
                TIMEOUT_MS
            } else {
                self.timeout_ms.into()
            }),
            request_bytes: if self.request_bytes == 0 {
                REQUEST_BYTES
            } else {
                self.request_bytes
            },
            response_bytes: if self.response_bytes == 0 {
                RESPONSE_BYTES
            } else {
                self.response_bytes
            },
        })
    }
}

pub struct Server {
    shutdown: oneshot::Sender<()>,
    thread: thread::JoinHandle<()>,
}

fn start(config: Config) -> io::Result<(Server, u16)> {
    let (shutdown, stop) = oneshot::channel();
    let (ready, bound) = mpsc::sync_channel(1);
    let thread = thread::Builder::new()
        .name("phpc-http".into())
        .spawn(move || {
            let run = || -> io::Result<()> {
                let runtime = tokio::runtime::Builder::new_current_thread()
                    .enable_all()
                    .build()?;
                runtime.block_on(async {
                    let listener = tokio::net::TcpListener::bind(config.bind)
                        .await
                        .map_err(|e| io::Error::other(format!("bind {}: {e}", config.bind)))?;
                    let port = listener.local_addr()?.port();
                    let worker =
                        tokio::time::timeout(config.timeout, worker::Worker::start(&config.worker))
                            .await
                            .map_err(|_| io::Error::other("worker readiness timed out"))?
                            .map_err(|e| io::Error::other(format!("start worker: {e}")))?;
                    if ready.send(Ok(port)).is_ok() {
                        tokio::select! {
                            _ = stop => (),
                            _ = http::serve(listener, config, worker) => (),
                        }
                    }
                    Ok(())
                })
            };
            if let Err(error) = run() {
                let _ = ready.send(Err(error));
            }
        })?;
    match bound
        .recv()
        .unwrap_or_else(|_| Err(io::Error::other("supervisor exited during startup")))
    {
        Ok(port) => Ok((Server { shutdown, thread }, port)),
        Err(error) => {
            let _ = thread.join();
            Err(error)
        }
    }
}

/// # Safety
/// Supply a readable config with valid C strings and a writable output slot.
/// A non-null error buffer must be writable for capacity bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn phpc_server_start_v1(
    config: *const ServerConfig,
    out: *mut *mut Server,
    error: *mut c_char,
    capacity: usize,
) -> i32 {
    let Some(out) = (unsafe { out.as_mut() }) else {
        return -1;
    };
    *out = std::ptr::null_mut();
    let result = unsafe { config.as_ref() }
        .ok_or_else(|| io::Error::other("missing server config"))
        .and_then(|config| unsafe { config.copy() })
        .and_then(start);
    match result {
        Ok((server, port)) => {
            *out = Box::into_raw(Box::new(server));
            port.into()
        }
        Err(e) => {
            if !error.is_null() && capacity != 0 {
                let message = e.to_string();
                let n = message.len().min(capacity - 1);
                unsafe {
                    std::ptr::copy_nonoverlapping(message.as_ptr(), error.cast(), n);
                    *error.add(n) = 0;
                }
            }
            -1
        }
    }
}

/// # Safety
/// Pass NULL or the live handle returned by start, exactly once.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn phpc_server_stop_v1(server: *mut Server) {
    if !server.is_null() {
        let server = unsafe { Box::from_raw(server) };
        server.stop();
    }
}

impl Server {
    fn stop(self) {
        let _ = self.shutdown.send(());
        let _ = self.thread.join();
    }
}

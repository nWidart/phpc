//! Entry point linked into a web executable only.
mod bridge;
mod options;
pub(crate) mod proxy;

use crate::{control, http};
use std::env;
use std::ffi::{CStr, CString, c_char, c_int};
use std::io::{self, Write};
use std::os::fd::FromRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::net::UnixStream;
use tokio::signal::unix::{SignalKind, signal};

fn inherited_socket() -> io::Result<UnixStream> {
    let fd = env::var("PHPC_WORKER_FD")
        .ok()
        .and_then(|s| s.parse::<c_int>().ok())
        .filter(|&n| n >= 3)
        .ok_or_else(|| io::Error::other("missing inherited worker socket"))?;
    // This is the single-threaded worker entry, before PHP startup. Take
    // ownership only after the descriptor has been checked and made private.
    unsafe {
        env::remove_var("PHPC_WORKER_FD");
        if libc::fcntl(fd, libc::F_SETFD, libc::FD_CLOEXEC) < 0 {
            return Err(io::Error::last_os_error());
        }
        let socket = UnixStream::from_raw_fd(fd);
        socket.peer_addr()?;
        Ok(socket)
    }
}

fn site(args: &[&str], run: bridge::Run, public: &'static [u8]) -> io::Result<c_int> {
    let executable = env::current_exe()?;
    if args == ["--phpc-worker"] {
        let path = CString::new(executable.as_os_str().as_bytes())?;
        return Ok(bridge::serve(inherited_socket()?, &path, run));
    }
    let probe = args.strip_prefix(&["healthcheck"]);
    let config = options::parse(executable.clone(), probe.unwrap_or(args), public)?;
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?
        .block_on(async {
            if probe.is_some() {
                control::check(&executable, config.bind)
                    .await
                    .map_err(|e| io::Error::other(format!("healthcheck {}: {e}", config.bind)))?;
                return Ok(0);
            }
            let mut interrupt = signal(SignalKind::interrupt())?;
            let mut terminate = signal(SignalKind::terminate())?;
            let stop = async {
                tokio::select! {
                    _ = interrupt.recv() => (),
                    _ = terminate.recv() => (),
                }
            };
            http::serve(config, stop, |address| {
                let socket = control::Control::bind(&executable, address)
                    .map_err(|e| io::Error::other(format!("bind control socket: {e}")))?;
                writeln!(io::stdout(), "Listening on http://{address}")?;
                Ok(Some(socket))
            })
            .await?;
            Ok(0)
        })
}

/// # Safety
/// Called once from site.c with main's argument vector and phpc_web_run.
/// public points to public_len immutable bytes linked into the executable.
/// The SAPI must follow the callback and lifetime contract in web.h.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn phpc_site_main_v2(
    argc: c_int,
    argv: *const *const c_char,
    run: bridge::Run,
    public: *const u8,
    public_len: usize,
) -> c_int {
    let public = unsafe { std::slice::from_raw_parts(public, public_len) };
    let args = unsafe { std::slice::from_raw_parts(argv, argc as usize) };
    let parsed = args
        .iter()
        .skip(1)
        .map(|p| unsafe { CStr::from_ptr(*p) }.to_str())
        .collect::<Result<Vec<_>, _>>();
    parsed
        .map_err(io::Error::other)
        .and_then(|args| site(&args, run, public))
        .unwrap_or_else(|e| {
            eprintln!("phpc: {e}");
            1
        })
}

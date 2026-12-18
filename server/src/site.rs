//! Entry point linked into a web executable only.
mod bridge;

use crate::{Config, REQUEST_BYTES, RESPONSE_BYTES, TIMEOUT_MS, start};
use std::env;
use std::ffi::{CStr, CString, c_char, c_int};
use std::io::{self, Write};
use std::net::{IpAddr, SocketAddr};
use std::os::fd::FromRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::net::UnixStream;
use std::time::Duration;

fn address(args: &[&str]) -> io::Result<SocketAddr> {
    let mut host = None;
    let mut port = None;
    let mut args = args.iter().copied();
    while let Some(flag) = args.next() {
        match (flag, args.next()) {
            ("--host", Some(s)) if host.is_none() => host = Some(s),
            ("--port", Some(s)) if port.is_none() => port = Some(s),
            _ => return Err(io::Error::other("usage: site [--host IP] [--port PORT]")),
        }
    }
    let setting = |arg: Option<&str>, key, default: &str| match arg {
        Some(s) => Ok(s.to_owned()),
        None => match env::var(key) {
            Ok(s) => Ok(s),
            Err(env::VarError::NotPresent) => Ok(default.to_owned()),
            Err(_) => Err(io::Error::other(format!("invalid {key}"))),
        },
    };
    let ip: IpAddr = setting(host, "PHPC_HOST", "127.0.0.1")?
        .parse()
        .map_err(|_| io::Error::other("expected a numeric IP address for --host or PHPC_HOST"))?;
    let port = setting(port, "PORT", "8000")?
        .parse()
        .map_err(|_| io::Error::other("expected 0..65535 for --port or PORT"))?;
    Ok(SocketAddr::new(ip, port))
}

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
    // Block termination before starting threads, so sigwait can shut down
    // the supervisor and reap its child. Undo the inherited mask on exec.
    let mut signals = unsafe { std::mem::zeroed() };
    let worker = args == ["--phpc-worker"];
    unsafe {
        libc::sigemptyset(&mut signals);
        libc::sigaddset(&mut signals, libc::SIGINT);
        libc::sigaddset(&mut signals, libc::SIGTERM);
        let how = if worker {
            libc::SIG_UNBLOCK
        } else {
            libc::SIG_BLOCK
        };
        let rc = libc::pthread_sigmask(how, &signals, std::ptr::null_mut());
        if rc != 0 {
            return Err(io::Error::from_raw_os_error(rc));
        }
    }
    if worker {
        let path = CString::new(executable.as_os_str().as_bytes())?;
        return Ok(bridge::serve(inherited_socket()?, &path, run));
    }
    let mut bind = address(args)?;
    let (server, port) = start(Config {
        assets: crate::assets::Manifest::parse(public)?,
        worker: executable,
        bind,
        timeout: Duration::from_millis(TIMEOUT_MS),
        request_bytes: REQUEST_BYTES,
        response_bytes: RESPONSE_BYTES,
    })?;
    bind.set_port(port);
    let result = writeln!(io::stdout(), "Listening on http://{bind}").and_then(|_| {
        let mut signal = 0;
        let rc = unsafe { libc::sigwait(&signals, &mut signal) };
        if rc != 0 {
            return Err(io::Error::from_raw_os_error(rc));
        }
        Ok(0)
    });
    server.stop();
    result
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

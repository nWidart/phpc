use crate::{Config, REQUEST_BYTES, RESPONSE_BYTES, TIMEOUT_MS};
use std::env;
use std::io;
use std::net::{IpAddr, SocketAddr};
use std::path::PathBuf;
use std::time::Duration;

fn setting(arg: Option<&str>, key: &str, default: &str) -> io::Result<String> {
    if let Some(value) = arg {
        return Ok(value.to_owned());
    }
    match env::var(key) {
        Ok(s) => Ok(s),
        Err(env::VarError::NotPresent) => Ok(default.to_owned()),
        Err(_) => Err(io::Error::other(format!("invalid {key}"))),
    }
}

fn duration(flag: &str, arg: Option<&str>, default: Duration) -> io::Result<Duration> {
    match arg {
        None => Ok(default),
        Some(s) => s
            .parse::<u32>()
            .ok()
            .filter(|&n| n > 0)
            .map(|n| Duration::from_millis(n.into()))
            .ok_or_else(|| io::Error::other(format!("expected positive milliseconds for {flag}"))),
    }
}

pub fn parse(executable: PathBuf, args: &[&str], public: &'static [u8]) -> io::Result<Config> {
    let mut host = None;
    let mut port = None;
    let mut workers = None;
    let mut proxy = None;
    let mut max_requests = None;
    let mut queue = None;
    let mut timeout = None;
    let mut queue_timeout = None;
    let mut drain = None;
    let mut args = args.iter().copied();
    while let Some(flag) = args.next() {
        let field = match flag {
            "--host" => &mut host,
            "--port" => &mut port,
            "--workers" => &mut workers,
            "--trusted-proxy" => &mut proxy,
            "--max-requests" => &mut max_requests,
            "--queue" => &mut queue,
            "--timeout-ms" => &mut timeout,
            "--queue-timeout-ms" => &mut queue_timeout,
            "--drain-timeout-ms" => &mut drain,
            _ => return Err(io::Error::other(format!("unknown server option {flag}"))),
        };
        if field.is_some() {
            return Err(io::Error::other(format!("duplicate {flag}")));
        }
        *field = Some(
            args.next()
                .ok_or_else(|| io::Error::other(format!("missing value for {flag}")))?,
        );
    }
    let ip: IpAddr = setting(host, "PHPC_HOST", "127.0.0.1")?
        .parse()
        .map_err(|_| io::Error::other("expected a numeric IP address for --host or PHPC_HOST"))?;
    let port = setting(port, "PORT", "8000")?
        .parse()
        .map_err(|_| io::Error::other("expected 0..65535 for --port or PORT"))?;
    let workers = setting(workers, "PHPC_WORKERS", "2")?
        .parse()
        .ok()
        .filter(|n| (1..=64).contains(n))
        .ok_or_else(|| io::Error::other("expected 1..64 for --workers or PHPC_WORKERS"))?;
    let queue = queue
        .unwrap_or("16")
        .parse()
        .ok()
        .filter(|n| *n <= 1024)
        .ok_or_else(|| io::Error::other("expected 0..1024 for --queue"))?;
    let timeout = duration("--timeout-ms", timeout, Duration::from_millis(TIMEOUT_MS))?;
    Ok(Config {
        site: Some(crate::SiteOptions {
            trusted_proxy: proxy
                .map(|s: &str| {
                    s.parse()
                        .map_err(|_| io::Error::other("expected a numeric IP for --trusted-proxy"))
                })
                .transpose()?,
            max_requests: max_requests
                .map(|s: &str| {
                    s.parse()
                        .ok()
                        .filter(|&n| n > 0)
                        .ok_or_else(|| io::Error::other("expected a positive --max-requests"))
                })
                .transpose()?,
        }),
        assets: crate::assets::Manifest::parse(public)?,
        worker: executable,
        bind: SocketAddr::new(ip, port),
        workers,
        queue,
        timeout,
        queue_timeout: duration("--queue-timeout-ms", queue_timeout, timeout)?,
        drain_timeout: duration("--drain-timeout-ms", drain, Duration::from_secs(5))?,
        request_bytes: REQUEST_BYTES,
        response_bytes: RESPONSE_BYTES,
    })
}

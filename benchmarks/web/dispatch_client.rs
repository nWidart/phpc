//! rustc --edition 2024 -O benchmarks/web/dispatch_client.rs -o dispatch-client
//! One closed-loop thread per client. No connection reuse, retries or pipelining.

use std::{
    env, fs,
    io::{Read, Write},
    net::{Ipv4Addr, SocketAddr, TcpStream},
    process,
    sync::Barrier,
    thread,
    time::{Duration, Instant},
};

const TIMEOUT: Duration = Duration::from_secs(10);
const OVERHEAD: usize = 64 * 1024;
type Result<T> = std::result::Result<T, &'static str>;

// The web server streams dynamic GETs through the worker's END frame. Hyper
// uses chunked encoding even if PHP originally supplied a Content-Length.
fn check_chunks(mut wire: &[u8], mut expected: &[u8]) -> Result<()> {
    loop {
        let n = wire
            .iter()
            .position(|&b| b == b'\r')
            .ok_or("missing chunk size")?;
        let (digits, rest) = wire.split_at(n);
        if !digits.iter().all(u8::is_ascii_hexdigit) {
            return Err("invalid chunk size");
        }
        let size = usize::from_str_radix(str::from_utf8(digits).unwrap(), 16)
            .map_err(|_| "invalid chunk size")?;
        let data = rest.strip_prefix(b"\r\n").ok_or("invalid chunk header")?;
        if size == 0 {
            return if data == b"\r\n" && expected.is_empty() {
                Ok(())
            } else {
                Err("unexpected end of chunked response")
            };
        }
        let (chunk, tail) = data.split_at_checked(size).ok_or("truncated chunk")?;
        expected = expected.strip_prefix(chunk).ok_or("unexpected body")?;
        wire = tail.strip_prefix(b"\r\n").ok_or("invalid chunk boundary")?;
    }
}

fn check_response(raw: &[u8], expected: &[u8]) -> Result<()> {
    let end = raw
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .ok_or("incomplete headers")?;
    let head = str::from_utf8(&raw[..end]).map_err(|_| "invalid header encoding")?;
    let body = &raw[end + 4..];
    let mut lines = head.split("\r\n");
    if lines.next() != Some("HTTP/1.1 200 OK") {
        return Err("unexpected HTTP status");
    }
    let mut length = None;
    let mut chunked = false;
    for line in lines {
        let (name, value) = line.split_once(':').ok_or("malformed header")?;
        if name.is_empty()
            || !name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"!#$%&'*+-.^_|~\x60".contains(&b))
            || value.bytes().any(|b| b.is_ascii_control() && b != b'\t')
        {
            return Err("invalid header");
        }
        let value = value.trim_matches([' ', '\t']);
        if name.eq_ignore_ascii_case("content-length") {
            if length.is_some() || !value.bytes().all(|b| b.is_ascii_digit()) {
                return Err("invalid content length");
            }
            length = Some(
                value
                    .parse::<usize>()
                    .map_err(|_| "invalid content length")?,
            );
        } else if name.eq_ignore_ascii_case("transfer-encoding") {
            if chunked || !value.eq_ignore_ascii_case("chunked") {
                return Err("invalid transfer encoding");
            }
            chunked = true;
        }
    }
    match (length, chunked) {
        (None, true) => check_chunks(body, expected),
        (Some(n), false) if n == body.len() && body == expected => Ok(()),
        (Some(_), false) => Err("unexpected body or length"),
        _ => Err("missing or ambiguous framing"),
    }
}

struct Workload {
    address: SocketAddr,
    request: String,
    expected: Vec<u8>,
    count: usize,
    ready: Barrier,
}

impl Workload {
    fn client(&self) -> Result<(Instant, Instant, Vec<u128>)> {
        let mut samples = Vec::with_capacity(self.count);
        let mut raw = Vec::with_capacity(self.expected.len() + 4096);
        self.ready.wait();
        let start = Instant::now();
        let mut finished = start;
        for _ in 0..self.count {
            raw.clear();
            let before = Instant::now();
            let mut socket =
                TcpStream::connect_timeout(&self.address, TIMEOUT).map_err(|_| "connect failed")?;
            socket
                .set_read_timeout(Some(TIMEOUT))
                .map_err(|_| "read timeout setup failed")?;
            socket
                .set_write_timeout(Some(TIMEOUT))
                .map_err(|_| "write timeout setup failed")?;
            socket
                .write_all(self.request.as_bytes())
                .map_err(|_| "write failed")?;
            // Require clean EOF, including the final chunk and no trailing data.
            let limit = self.expected.len() + OVERHEAD + 1;
            socket
                .take(limit as u64)
                .read_to_end(&mut raw)
                .map_err(|_| "read failed")?;
            finished = Instant::now();
            if raw.len() == limit {
                return Err("oversized response");
            }
            check_response(&raw, &self.expected)?;
            samples.push((finished - before).as_nanos());
        }
        Ok((start, finished, samples))
    }
}

fn run() -> Result<()> {
    let mut args = env::args_os()
        .skip(1)
        .map(|s| s.into_string().map_err(|_| "invalid argument encoding"))
        .collect::<Result<Vec<_>>>()?;
    let accept = if args.len() == 6 {
        args.pop().unwrap()
    } else {
        String::from("application/json")
    };
    if !matches!(accept.as_str(), "application/json" | "text/html") {
        return Err("expected application/json or text/html");
    }
    let [port, path, file, clients, count] = args.as_slice() else {
        return Err(
            "usage: dispatch-client PORT PATH EXPECTED_BODY_FILE CLIENTS REQUESTS_PER_CLIENT [ACCEPT]",
        );
    };
    let port = port.parse::<u16>().map_err(|_| "invalid port")?;
    let clients = clients.parse::<usize>().map_err(|_| "invalid clients")?;
    let count = count
        .parse::<usize>()
        .map_err(|_| "invalid request count")?;
    if port == 0
        || !path.starts_with('/')
        || !path.bytes().all(|b| b.is_ascii_graphic() && b != b'#')
    {
        return Err("invalid port or path");
    }
    if !(1..=256).contains(&clients) || count == 0 || count > 10_000_000 / clients {
        return Err("expected 1..256 clients and 1..10000000 total requests");
    }
    let job = Workload {
        address: (Ipv4Addr::LOCALHOST, port).into(),
        request: format!(
            "GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAccept: {accept}\r\nConnection: close\r\n\r\n"
        ),
        expected: fs::read(file).map_err(|_| "expected body unavailable")?,
        count,
        ready: Barrier::new(clients),
    };
    let runs = thread::scope(|scope| {
        let handles: Vec<_> = (0..clients)
            .map(|_| {
                thread::Builder::new()
                    .spawn_scoped(scope, || job.client())
                    .unwrap_or_else(|_| {
                        // Already started threads cannot progress through the barrier.
                        eprintln!("client thread creation failed");
                        process::exit(1)
                    })
            })
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().map_err(|_| "client panicked")?)
            .collect::<Result<Vec<_>>>()
    })?;
    // Validation between requests affects throughput, not individual latency.
    let first = runs.iter().map(|r| r.0).min().unwrap();
    let last = runs.iter().map(|r| r.1).max().unwrap();
    let wall = (last - first).as_nanos();
    let samples: Vec<_> = runs.into_iter().flat_map(|r| r.2).collect();
    println!("{{\"wall_ns\":{wall},\"samples_ns\":{samples:?}}}");
    Ok(())
}

fn main() {
    if let Err(message) = run() {
        eprintln!("{message}");
        process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_binary_body_and_repeated_headers() {
        let raw = b"HTTP/1.1 200 OK\r\nSet-Cookie: a\r\nSet-Cookie: b\r\nCoNtEnt-LENGTH:\t3 \r\n\r\n\0\xff\n";
        assert!(check_response(raw, b"\0\xff\n").is_ok());
        assert!(check_response(raw, b"\0\xfe\n").is_err());
    }

    #[test]
    fn malformed_or_ambiguous_responses() {
        for raw in [
            b"HTTP/1.1 500 Error\r\nContent-Length: 1\r\n\r\na".as_slice(),
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\n",
            b"HTTP/1.1 200 OK\r\n\r\na",
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\ncontent-length: 1\r\n\r\na",
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nTransfer-Encoding: chunked\r\n\r\na",
            b"HTTP/1.1 200 OK\r\nContent-Length: +1\r\n\r\na",
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nBad Header: x\r\n\r\na",
            b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\na",
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\naa",
        ] {
            assert!(check_response(raw, b"a").is_err());
        }
    }

    #[test]
    fn streamed_body_requires_complete_and_exact_chunks() {
        let raw =
            b"HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n1\r\na\r\n2\r\nbc\r\n0\r\n\r\n";
        assert!(check_response(raw, b"abc").is_ok());
        assert!(check_response(raw, b"abd").is_err());
        for len in 0..raw.len() {
            assert!(check_response(&raw[..len], b"abc").is_err());
        }
        for wire in [
            "0\r\n\r\n",
            "1\r\na\r\n0\r\n\r\n",
            "3\r\nabc\r\n0\r\n\r\nx",
            "+3\r\nabc\r\n0\r\n\r\n",
            "3\r\nabc\n0\r\n\r\n",
            "ffffffffffffffff\r\nabc",
        ] {
            assert!(check_chunks(wire.as_bytes(), b"abc").is_err());
        }
    }
}

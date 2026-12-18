//! Small response reader for trusted fixtures with explicit lengths. It is
//! intentionally stricter than a general HTTP client.
use super::Response;
use std::io::{self, BufRead, BufReader};
use std::net::TcpStream;
use std::time::{Duration, Instant};

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid worker response")
}

fn available(input: &mut BufReader<TcpStream>, deadline: Instant) -> io::Result<&[u8]> {
    let remaining = deadline
        .checked_duration_since(Instant::now())
        .filter(|t| !t.is_zero())
        .ok_or(io::ErrorKind::TimedOut)?;
    if input.buffer().is_empty() {
        input.get_ref().set_read_timeout(Some(remaining))?;
    }
    let bytes = input.fill_buf()?;
    if bytes.is_empty() {
        return Err(io::ErrorKind::UnexpectedEof.into());
    }
    Ok(bytes)
}

pub(super) fn read(input: &mut BufReader<TcpStream>, deadline: Instant) -> io::Result<Response> {
    let mut line = Vec::new();
    let mut headers = Vec::new();
    let mut status = None;
    let mut length = None;
    let mut budget = 16384;
    loop {
        let data = available(input, deadline)?;
        let end = data.iter().position(|&b| b == b'\n');
        let n = end.map_or(data.len(), |i| i + 1);
        if n > budget {
            return Err(invalid());
        }
        budget -= n;
        line.extend_from_slice(&data[..n]);
        input.consume(n);
        if end.is_none() {
            continue;
        }
        let field = std::str::from_utf8(&line)
            .ok()
            .and_then(|s| s.strip_suffix("\r\n"))
            .ok_or_else(invalid)?;
        if field.bytes().any(|b| b.is_ascii_control() && b != b'\t') {
            return Err(invalid());
        }
        if status.is_none() {
            let code = field
                .strip_prefix("HTTP/1.1 ")
                .and_then(|s| s.split_once(' '))
                .ok_or_else(invalid)?
                .0;
            if code.len() != 3 || !code.bytes().all(|b| b.is_ascii_digit()) {
                return Err(invalid());
            }
            status = Some(code.parse::<u16>().map_err(|_| invalid())?);
        } else if field.is_empty() {
            break;
        } else {
            let (key, value) = field.split_once(':').ok_or_else(invalid)?;
            if key.is_empty()
                || !key.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
                || headers.len() >= 64
            {
                return Err(invalid());
            }
            let key = key.to_ascii_lowercase();
            let value = value.trim_matches([' ', '\t']);
            match key.as_str() {
                "content-length" => {
                    if length.is_some() || !value.bytes().all(|b| b.is_ascii_digit()) {
                        return Err(invalid());
                    }
                    length = Some(value.parse::<usize>().map_err(|_| invalid())?);
                }
                "transfer-encoding" | "connection" | "upgrade" => return Err(invalid()),
                _ => {}
            }
            headers.push((key, value.to_owned()));
        }
        line.clear();
    }
    let status = status
        .filter(|s| (200..600).contains(s))
        .ok_or_else(invalid)?;
    let len = length.filter(|&n| n <= 65536).ok_or_else(invalid)?;
    let mut body = Vec::with_capacity(len);
    while body.len() < len {
        let data = available(input, deadline)?;
        let n = data.len().min(len - body.len());
        body.extend_from_slice(&data[..n]);
        input.consume(n);
    }
    Ok(Response {
        status,
        headers,
        body,
        queued: Duration::ZERO,
        elapsed: Duration::ZERO,
    })
}

//! Version 1 of the private, half-duplex worker stream.
use axum::http::{HeaderName, HeaderValue, StatusCode, header};
use std::io::{self, ErrorKind};
use std::net::SocketAddr;
use tokio::io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt};

const VERSION: u8 = 1;
pub const READY: u8 = 0;
pub const REQUEST: u8 = 1;
pub const REQUEST_DATA: u8 = 2;
pub const REQUEST_END: u8 = 3;
pub const RESPONSE: u8 = 4;
pub const RESPONSE_DATA: u8 = 5;
pub const RESPONSE_END: u8 = 6;
pub const MAX_HEADERS: usize = 100;
pub const CHUNK: usize = 16 * 1024;
pub const MAX_METADATA: usize = 64 * 1024;

pub fn invalid() -> io::Error {
    io::Error::new(ErrorKind::InvalidData, "invalid worker message")
}

fn check(kind: u8, len: usize) -> io::Result<()> {
    match kind {
        READY | REQUEST_END | RESPONSE_END if len == 0 => Ok(()),
        REQUEST | RESPONSE if (1..=MAX_METADATA).contains(&len) => Ok(()),
        REQUEST_DATA | RESPONSE_DATA if (1..=CHUNK).contains(&len) => Ok(()),
        _ => Err(invalid()),
    }
}

// The supervisor uses Tokio, while the single-threaded SAPI callbacks use
// blocking I/O. Both validate the same header before reading a payload.
pub fn frame(id: u64, kind: u8, len: usize) -> io::Result<[u8; 14]> {
    check(kind, len)?;
    let mut head = [0; 14];
    head[..2].copy_from_slice(&[VERSION, kind]);
    head[2..10].copy_from_slice(&id.to_be_bytes());
    head[10..].copy_from_slice(&(len as u32).to_be_bytes());
    Ok(head)
}

pub fn parse_frame(head: [u8; 14], id: u64, allowed: &[u8]) -> io::Result<(u8, usize)> {
    let kind = head[1];
    if head[0] != VERSION || !allowed.contains(&kind) || head[2..10] != id.to_be_bytes() {
        return Err(invalid());
    }
    let len = u32::from_be_bytes(head[10..].try_into().unwrap()) as usize;
    check(kind, len)?;
    Ok((kind, len))
}

pub async fn send(
    stream: &mut (impl AsyncWrite + Unpin),
    id: u64,
    kind: u8,
    data: &[u8],
) -> io::Result<()> {
    stream.write_all(&frame(id, kind, data.len())?).await?;
    stream.write_all(data).await
}

pub async fn receive(
    stream: &mut (impl AsyncRead + Unpin),
    id: u64,
    allowed: &[u8],
) -> io::Result<(u8, Vec<u8>)> {
    let mut head = [0; 14];
    stream.read_exact(&mut head).await?;
    let (kind, len) = parse_frame(head, id, allowed)?;
    let mut data = vec![0; len];
    stream.read_exact(&mut data).await?;
    Ok((kind, data))
}

pub fn field(buf: &mut Vec<u8>, value: &[u8]) {
    buf.extend_from_slice(&(value.len() as u32).to_be_bytes());
    buf.extend_from_slice(value);
}

pub fn request(
    method: &str,
    target: &str,
    scheme: &str,
    local: SocketAddr,
    peer: SocketAddr,
    headers: &[httparse::Header<'_>],
) -> Vec<u8> {
    // All inputs come from the bounded HTTP head or the two TCP endpoints.
    let mut buf = Vec::new();
    for value in [method, target, "HTTP/1.1", scheme] {
        field(&mut buf, value.as_bytes());
    }
    for endpoint in [local, peer] {
        field(&mut buf, endpoint.ip().to_string().as_bytes());
        buf.extend_from_slice(&endpoint.port().to_be_bytes());
    }
    buf.extend_from_slice(&(headers.len() as u16).to_be_bytes());
    for pair in headers {
        field(&mut buf, pair.name.as_bytes());
        field(&mut buf, pair.value);
    }
    buf
}

fn take<'a>(buf: &mut &'a [u8], len: usize) -> io::Result<&'a [u8]> {
    buf.split_off(..len).ok_or_else(invalid)
}

pub fn number(buf: &mut &[u8]) -> io::Result<u16> {
    Ok(u16::from_be_bytes(take(buf, 2)?.try_into().unwrap()))
}

pub fn bytes<'a>(buf: &mut &'a [u8]) -> io::Result<&'a [u8]> {
    let len = u32::from_be_bytes(take(buf, 4)?.try_into().unwrap());
    take(buf, len as usize)
}

pub fn content_length(value: &[u8]) -> Option<u64> {
    if !value.iter().all(u8::is_ascii_digit) {
        return None;
    }
    std::str::from_utf8(value).ok()?.parse().ok()
}

pub struct ResponseHead {
    pub status: StatusCode,
    pub headers: Vec<(HeaderName, HeaderValue)>,
    pub length: Option<u64>,
}

pub fn response(mut data: &[u8]) -> io::Result<ResponseHead> {
    let code = number(&mut data)?;
    let count = number(&mut data)? as usize;
    if !(200..=599).contains(&code) || count > MAX_HEADERS {
        return Err(invalid());
    }
    let status = StatusCode::from_u16(code).map_err(|_| invalid())?;
    let mut headers = Vec::with_capacity(count);
    let mut length = None;
    for _ in 0..count {
        let name = HeaderName::from_bytes(bytes(&mut data)?).map_err(|_| invalid())?;
        let value = HeaderValue::from_bytes(bytes(&mut data)?).map_err(|_| invalid())?;
        // Only the supervisor controls connection lifetime and HTTP framing.
        match name {
            header::CONNECTION
            | header::TRANSFER_ENCODING
            | header::UPGRADE
            | header::TRAILER
            | header::TE => return Err(invalid()),
            header::CONTENT_LENGTH => {
                if length.is_some() {
                    return Err(invalid());
                }
                length = Some(content_length(value.as_bytes()).ok_or_else(invalid)?);
            }
            _ if matches!(name.as_str(), "keep-alive" | "proxy-connection") => {
                return Err(invalid());
            }
            _ => {}
        }
        headers.push((name, value));
    }
    if !data.is_empty()
        || (code == 204 && length.is_some())
        || (code == 205 && length.is_some_and(|len| len != 0))
    {
        return Err(invalid());
    }
    Ok(ResponseHead {
        status,
        headers,
        length,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn frames_cross_one_byte_reads_and_writes() {
        let (mut tx, mut rx) = tokio::io::duplex(1);
        let id = 0x1234_5678_9abc_def0;
        let (write, read) = tokio::join!(
            send(&mut tx, id, RESPONSE_DATA, b"\0a\xff"),
            receive(&mut rx, id, &[RESPONSE_DATA, RESPONSE_END])
        );
        write.unwrap();
        assert_eq!(read.unwrap(), (RESPONSE_DATA, b"\0a\xff".to_vec()));
    }

    #[tokio::test]
    async fn reject_length_before_reading_any_payload() {
        for (kind, len) in [
            (READY, 1),
            (RESPONSE_END, 1),
            (RESPONSE, 0),
            (RESPONSE, MAX_METADATA + 1),
            (RESPONSE_DATA, 0),
            (RESPONSE_DATA, CHUNK + 1),
            (99, 0),
        ] {
            let mut wire = vec![VERSION, kind];
            wire.extend_from_slice(&0u64.to_be_bytes());
            wire.extend_from_slice(&(len as u32).to_be_bytes());
            let err = receive(&mut wire.as_slice(), 0, &[kind]).await.unwrap_err();
            assert_eq!(err.kind(), ErrorKind::InvalidData);
        }
        check(RESPONSE, MAX_METADATA).unwrap();
        check(REQUEST_DATA, CHUNK).unwrap();
    }

    fn head(code: u16, fields: &[(&str, &str)]) -> Vec<u8> {
        let mut data = code.to_be_bytes().to_vec();
        data.extend_from_slice(&(fields.len() as u16).to_be_bytes());
        for (name, value) in fields {
            field(&mut data, name.as_bytes());
            field(&mut data, value.as_bytes());
        }
        data
    }

    #[test]
    fn response_requires_exact_metadata_and_a_final_status() {
        let mut data = head(200, &[("X-Name", "test")]);
        for n in 0..data.len() {
            assert!(response(&data[..n]).is_err());
        }
        response(&data).unwrap();
        data.push(0);
        assert!(response(&data).is_err());
        for code in [0, 101, 199, 600, 999] {
            assert!(response(&head(code, &[])).is_err());
        }
        let fields = [("X", "v"); MAX_HEADERS + 1];
        response(&head(599, &fields[..MAX_HEADERS])).unwrap();
        assert!(response(&head(200, &fields)).is_err());
        assert!(response(&[0, 200, 0, 1, 255, 255, 255, 255]).is_err());
    }

    #[test]
    fn header_pairs_keep_their_wire_order() {
        let fields = [
            ("set-cookie", "a=1"),
            ("x-test", "1"),
            ("set-cookie", "b=2"),
        ];
        let parsed = response(&head(200, &fields)).unwrap();
        let pairs: Vec<_> = parsed
            .headers
            .iter()
            .map(|(name, value)| (name.as_str(), value.to_str().unwrap()))
            .collect();
        assert_eq!(pairs, fields);
    }

    #[test]
    fn reject_invalid_headers_and_worker_control_of_http_framing() {
        for pair in [
            ("bad name", "x"),
            ("X", "a\r\nb: c"),
            ("X", "\0"),
            ("Connection", "close"),
            ("Transfer-Encoding", "chunked"),
            ("Upgrade", "x"),
            ("TRAILER", "X"),
            ("TE", "trailers"),
            ("Keep-Alive", "x"),
            ("Proxy-Connection", "x"),
            ("Content-Length", "+1"),
            ("Content-Length", "1, 1"),
            ("Content-Length", "18446744073709551616"),
        ] {
            assert!(response(&head(200, &[pair])).is_err(), "{pair:?}");
        }
        let length = ("Content-Length", "1");
        assert!(response(&head(200, &[length, length])).is_err());
        assert!(response(&head(204, &[length])).is_err());
        assert!(response(&head(205, &[length])).is_err());
    }
}

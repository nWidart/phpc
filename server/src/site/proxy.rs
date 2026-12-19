//! One trusted hop. Consume forwarding metadata here so PHP frameworks
//! cannot reinterpret a second, possibly client-supplied, chain.
use crate::http::host_parts;
use axum::http::StatusCode;
use httparse::Header;
use std::net::{IpAddr, SocketAddr};

pub fn apply(
    trusted: Option<IpAddr>,
    local: &mut SocketAddr,
    peer: &mut SocketAddr,
    headers: &mut Vec<Header<'_>>,
) -> Result<&'static str, StatusCode> {
    let bad = StatusCode::BAD_REQUEST;
    let mut scheme = "http";
    if trusted == Some(peer.ip()) {
        let single = |key: &str| {
            let mut fields = headers.iter().filter(|h| h.name.eq_ignore_ascii_case(key));
            let value = fields.next().ok_or(bad)?.value;
            if fields.next().is_some() {
                return Err(bad);
            }
            Ok(value)
        };
        let host = single("x-forwarded-host")?;
        let (_, port) = host_parts(host).ok_or(bad)?;
        scheme = match single("x-forwarded-proto")? {
            b"http" => "http",
            b"https" => "https",
            _ => return Err(bad),
        };
        let ip = std::str::from_utf8(single("x-forwarded-for")?)
            .map_err(|_| bad)?
            .parse()
            .map_err(|_| bad)?;
        local.set_port(port.unwrap_or(if scheme == "https" { 443 } else { 80 }));
        *peer = SocketAddr::new(ip, 0);
        headers
            .iter_mut()
            .find(|h| h.name.eq_ignore_ascii_case("host"))
            .ok_or(bad)?
            .value = host;
    }
    headers.retain(|h| {
        // PHP normalizes these spellings to the same $_SERVER keys.
        let name = h.name.to_ascii_lowercase().replace(['_', '.'], "-");
        !matches!(name.as_str(), "forwarded" | "x-real-ip") && !name.starts_with("x-forwarded-")
    });
    Ok(scheme)
}

//! One logical session against benchmarks/laravel/auth.php.
use phpc::pool::Response;
use serde_json::{Value, json};
use std::io::{self, Write};

#[derive(Default)]
pub struct Client {
    position: usize,
    jar: Option<Jar>,
}

struct Jar {
    session: String,
    xsrf: String,
    token: String,
}

const CYCLE: usize = 6;

impl Client {
    /// Zero-based index of the next request in this cycle.
    pub fn step(&self) -> usize {
        self.position % CYCLE
    }

    fn user(&self) -> usize {
        1 + self.position / CYCLE
    }

    pub fn request(&self) -> Vec<u8> {
        let action = match self.step() {
            0 | 5 => "GET /who",
            1 if self.user() == 1 => "POST /login/1",
            1 => "POST /login/2",
            2 => "GET /private",
            3 => "GET /fail",
            4 => "POST /logout",
            _ => unreachable!(),
        };
        let mut frame =
            format!("{action} HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n")
                .into_bytes();
        if let Some(jar) = &self.jar {
            if action.starts_with("POST ") {
                write!(frame, "X-XSRF-TOKEN: {}\r\n", jar.token).unwrap();
            }
            write!(
                frame,
                "Cookie: laravel-session={}; XSRF-TOKEN={}\r\n",
                jar.session, jar.xsrf
            )
            .unwrap();
        }
        frame.extend_from_slice(b"\r\n");
        frame
    }

    pub fn check(&mut self, response: &Response) -> io::Result<()> {
        let id = self.user();
        let (status, expected) = match self.step() {
            0 | 5 => (200, state(None, None, 1)),
            1 => (200, state(None, Some(id), 2)),
            2 => (200, state(Some(id), Some(id), 3)),
            3 => (409, json!({"message": format!("Conflict for {id}")})),
            // /fail incremented visits before aborting.
            4 => (200, state(Some(id), None, 5)),
            _ => unreachable!(),
        };
        if response.status != status
            || serde_json::from_slice::<Value>(&response.body).ok() != Some(expected)
        {
            return Err(io::Error::other("unexpected auth status or session state"));
        }

        let jar = Jar::read(response, self.jar.as_ref())?;
        self.position = (self.position + 1) % (2 * CYCLE);
        self.jar = (self.step() != 0).then_some(jar);
        Ok(())
    }
}

fn state(before: Option<usize>, after: Option<usize>, visit: usize) -> Value {
    json!({"before": before, "after": after, "visit": visit, "rotated": before != after})
}

impl Jar {
    fn read(response: &Response, previous: Option<&Self>) -> io::Result<Self> {
        let invalid = || io::Error::other("expected fresh encrypted session and XSRF cookies");
        let mut session = None;
        let mut xsrf = None;
        for (name, field) in &response.headers {
            if name != "set-cookie" {
                continue;
            }
            let pair = field.split(';').next().unwrap();
            let (key, value) = pair.split_once('=').ok_or_else(invalid)?;
            match key {
                "laravel-session" if session.is_none() => session = Some(value),
                "XSRF-TOKEN" if xsrf.is_none() => xsrf = Some(value),
                _ => return Err(invalid()),
            }
        }
        let session = session.ok_or_else(invalid)?;
        let xsrf = xsrf.ok_or_else(invalid)?;
        if previous.is_some_and(|old| session == old.session || xsrf == old.xsrf) {
            return Err(invalid());
        }
        encrypted(session).ok_or_else(invalid)?;
        let token = encrypted(xsrf).ok_or_else(invalid)?;
        Ok(Self {
            session: session.into(),
            xsrf: xsrf.into(),
            token,
        })
    }
}

// Replay cookies verbatim, but send the unquoted base64 in X-XSRF-TOKEN.
// As in auth.py, inspect the envelope without needing the worker's key.
fn encrypted(cookie: &str) -> Option<String> {
    let mut bytes = cookie.bytes();
    let mut token = String::with_capacity(cookie.len());
    while let Some(mut byte) = bytes.next() {
        if byte == b'%' {
            let high = (bytes.next()? as char).to_digit(16)?;
            let low = (bytes.next()? as char).to_digit(16)?;
            byte = (high * 16 + low) as u8;
        }
        token.push(byte as char);
    }

    let data = token.trim_end_matches('=');
    if !token.len().is_multiple_of(4) || token.len() - data.len() > 2 {
        return None;
    }
    let mut decoded = Vec::with_capacity(token.len() / 4 * 3);
    let mut bits = 0;
    let mut buffer = 0u16;
    for byte in data.bytes() {
        let digit = match byte {
            b'A'..=b'Z' => byte - b'A',
            b'a'..=b'z' => byte - b'a' + 26,
            b'0'..=b'9' => byte - b'0' + 52,
            b'+' => 62,
            b'/' => 63,
            _ => return None,
        };
        buffer = (buffer << 6) | u16::from(digit);
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            decoded.push((buffer >> bits) as u8);
        }
    }
    let envelope: Value = serde_json::from_slice(&decoded).ok()?;
    for key in ["iv", "value", "mac"] {
        if envelope.get(key)?.as_str()?.is_empty() {
            return None;
        }
    }
    Some(token)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[test]
    fn invalid_identity_or_cookie_does_not_advance_the_client() {
        // Base64 fixtures only test the envelope shape. Laravel itself
        // authenticates cookies on the following request in the live test.
        let cookie = "eyJpdiI6ImEiLCJ2YWx1ZSI6ImIiLCJtYWMiOiJjIn0%3D";
        let mut client = Client::default();
        let mut response = Response {
            status: 200,
            body: state(None, None, 1).to_string().into_bytes(),
            headers: ["laravel-session", "XSRF-TOKEN"]
                .map(|name| ("set-cookie".to_owned(), format!("{name}={cookie}; path=/")))
                .into(),
            queued: Duration::ZERO,
            elapsed: Duration::ZERO,
        };
        client.check(&response).unwrap();
        let login = client.request();
        assert!(login.starts_with(b"POST /login/1 "));
        response.body = state(None, Some(1), 2).to_string().into_bytes();
        assert!(client.check(&response).is_err()); // repeated cookies
        for (_, field) in &mut response.headers {
            *field = field.replace(cookie, "eyJpdiI6ImQiLCJ2YWx1ZSI6ImUiLCJtYWMiOiJmIn0=");
        }
        response.body = state(None, Some(2), 2).to_string().into_bytes();
        assert!(client.check(&response).is_err());
        assert_eq!(client.request(), login);
        response.body = state(None, Some(1), 2).to_string().into_bytes();
        client.check(&response).unwrap();
        assert_eq!(client.step(), 2);
    }
}

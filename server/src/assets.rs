// The compiler supplies only the public suffix of the linked image. This
// module has no filesystem, PHP module or private resource lookup.
use axum::body::Body;
use axum::http::{HeaderValue, header};
use axum::response::Response;
use std::collections::BTreeMap;
use std::io;

pub struct Asset {
    media_type: HeaderValue,
    data: &'static [u8],
}

impl Asset {
    pub fn response(&self, head: bool) -> Response {
        let mut response = Response::new(if head {
            Body::empty()
        } else {
            Body::from(self.data)
        });
        let headers = response.headers_mut();
        headers.insert(header::CONTENT_TYPE, self.media_type.clone());
        headers.insert(header::CONTENT_LENGTH, self.data.len().into());
        headers.insert(
            header::X_CONTENT_TYPE_OPTIONS,
            HeaderValue::from_static("nosniff"),
        );
        response
    }
}

#[derive(Default)]
pub struct Manifest(BTreeMap<&'static str, Asset>);

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid public asset manifest")
}

fn field(input: &mut &'static [u8]) -> io::Result<&'static [u8]> {
    let len = input.iter().position(|&b| b == 0).ok_or_else(invalid)?;
    let (value, rest) = input.split_at(len);
    *input = &rest[1..];
    Ok(value)
}

impl Manifest {
    // Repeated path NUL, media type NUL, big-endian u64 length, raw bytes.
    // The map and response bodies borrow the executable for its lifetime.
    pub fn parse(mut input: &'static [u8]) -> io::Result<Self> {
        let mut files = BTreeMap::new();
        while !input.is_empty() {
            let path = std::str::from_utf8(field(&mut input)?).map_err(|_| invalid())?;
            if !path.starts_with('/')
                || path.contains(['\\', '%', '?', '#'])
                || path[1..]
                    .split('/')
                    .any(|s| s.is_empty() || s.starts_with('.'))
            {
                return Err(invalid());
            }
            let media_type = HeaderValue::from_bytes(field(&mut input)?).map_err(|_| invalid())?;
            let (size, rest) = input.split_first_chunk::<8>().ok_or_else(invalid)?;
            input = rest;
            let len = usize::try_from(u64::from_be_bytes(*size)).map_err(|_| invalid())?;
            let data = input.split_off(..len).ok_or_else(invalid)?;
            if files.insert(path, Asset { media_type, data }).is_some() {
                return Err(invalid());
            }
        }
        Ok(Self(files))
    }

    pub fn get(&self, target: &str) -> Option<&Asset> {
        if self.0.is_empty() {
            return None;
        }
        // Never normalize dot segments, collapse slashes, decode twice or
        // turn an escaped separator into a directory boundary.
        let path = target.split_once('?').map_or(target, |(p, _)| p);
        if !path.contains('%') {
            return self.0.get(path);
        }
        if path
            .as_bytes()
            .windows(3)
            .any(|s| s.eq_ignore_ascii_case(b"%2f"))
        {
            return None;
        }
        let decoded = percent_encoding::percent_decode_str(path)
            .decode_utf8()
            .ok()?;
        self.0.get(decoded.as_ref())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use http_body_util::BodyExt;

    #[test]
    fn rejects_truncated_duplicate_and_ambiguous_records() {
        let single = b"/x.css\0text/css\0\0\0\0\0\0\0\0\x01x";
        for end in 1..single.len() {
            assert!(Manifest::parse(&single[..end]).is_err());
        }
        for invalid in [
            &b"no-root\0text/css\0\0\0\0\0\0\0\0\0"[..],
            b"/../x\0text/css\0\0\0\0\0\0\0\0\0",
            b"/.hidden\0text/css\0\0\0\0\0\0\0\0\0",
            b"/x\0text/css\r\n\0\0\0\0\0\0\0\0\0",
            b"/x\0text/css\0\xff\xff\xff\xff\xff\xff\xff\xff",
            b"/x\0text/css\0\0\0\0\0\0\0\0\0/x\0text/css\0\0\0\0\0\0\0\0\0",
        ] {
            assert!(Manifest::parse(invalid).is_err());
        }
    }

    #[tokio::test]
    async fn lookup_decodes_once_and_preserves_binary_length_on_head() {
        let assets = Manifest::parse(b"/a/b +.png\0image/png\0\0\0\0\0\0\0\0\x03a\0\xff").unwrap();
        for path in [
            "/a%2fb%20+.png",
            "/a%2Fb%20+.png",
            "/a%5Cb%20+.png",
            "/a//b%20+.png",
            "/a/../a/b%20+.png",
            "/a/%2e/b%20+.png",
            "/a/b%2520+.png",
            "/a/b%ff+.png",
        ] {
            assert!(assets.get(path).is_none(), "{path}");
        }
        let asset = assets.get("/a/b%20+.png?v=1%2F2").unwrap();
        for head in [true, false] {
            let response = asset.response(head);
            assert_eq!(response.headers()[header::CONTENT_TYPE], "image/png");
            assert_eq!(response.headers()[header::CONTENT_LENGTH], "3");
            let body = response.into_body().collect().await.unwrap().to_bytes();
            assert_eq!(body.as_ref(), if head { &b""[..] } else { b"a\0\xff" });
        }
    }
}

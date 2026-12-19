//! Blocking end of the private stream. The PHP worker has no async runtime.
//! All Zend calls, including shutdown and bailouts, stay inside phpc_web_run.
use crate::REQUEST_BYTES;
use crate::protocol::{self, CHUNK, MAX_HEADERS, MAX_METADATA, bytes, field, invalid, number};
use std::ffi::{CStr, CString, c_char, c_int, c_void};
use std::io::{self, Read, Write};
use std::os::unix::net::UnixStream;

// Mirrors src/embedded/web/web.h. Only the worker invokes these callbacks,
// synchronously, with the original context and valid slices for each call.
#[repr(C)]
struct Header {
    name: *const c_char,
    value: *const c_char,
}

#[repr(C)]
struct Endpoint {
    address: *const c_char,
    port: u16,
}

#[repr(C)]
struct Request {
    method: *const c_char,
    target: *const c_char,
    protocol: *const c_char,
    scheme: *const c_char,
    server_name: *const c_char,
    server: Endpoint,
    peer: Endpoint,
    headers: *const Header,
    header_count: usize,
    body: *const u8,
    body_size: usize,
}

#[repr(C)]
pub struct Callbacks {
    ready: unsafe extern "C" fn(*mut c_void) -> bool,
    next: unsafe extern "C" fn(*mut c_void, *mut Request) -> c_int,
    status: unsafe extern "C" fn(*mut c_void, c_int) -> bool,
    header: unsafe extern "C" fn(*mut c_void, *const u8, usize, *const u8, usize) -> bool,
    chunk: unsafe extern "C" fn(*mut c_void, *const u8, usize) -> bool,
    complete: unsafe extern "C" fn(*mut c_void, c_int) -> bool,
}

pub type Run = unsafe extern "C" fn(*const c_char, *const Callbacks, *mut c_void) -> c_int;

#[derive(Default)]
struct Input {
    strings: Vec<CString>,
    headers: Vec<Header>,
    body: Vec<u8>,
}

impl Input {
    fn string(&mut self, data: &[u8]) -> io::Result<*const c_char> {
        let s = CString::new(data).map_err(|_| invalid())?;
        let ptr = s.as_ptr();
        self.strings.push(s);
        Ok(ptr)
    }

    fn request(&mut self, mut data: &[u8]) -> io::Result<Request> {
        let method = self.string(bytes(&mut data)?)?;
        let target = bytes(&mut data)?;
        if !std::str::from_utf8(target).is_ok_and(crate::http::valid_target) {
            return Err(invalid());
        }
        let target = self.string(target)?;
        let protocol = self.string(bytes(&mut data)?)?;
        let scheme = self.string(bytes(&mut data)?)?;
        let mut endpoint = || -> io::Result<Endpoint> {
            Ok(Endpoint {
                address: self.string(bytes(&mut data)?)?,
                port: number(&mut data)?,
            })
        };
        let server = endpoint()?;
        let peer = endpoint()?;
        let mut server_name = server.address;
        let count = number(&mut data)? as usize;
        if count > MAX_HEADERS {
            return Err(invalid());
        }
        for _ in 0..count {
            let name = bytes(&mut data)?;
            let value = bytes(&mut data)?;
            if name.eq_ignore_ascii_case(b"host") {
                let (host, _) = crate::http::host_parts(value).ok_or_else(invalid)?;
                server_name = self.string(host.as_bytes())?;
            }
            if name.eq_ignore_ascii_case(b"transfer-encoding") {
                continue; // the supervisor decoded the upload
            }
            let name = self.string(name)?;
            let value = self.string(value)?;
            self.headers.push(Header { name, value });
        }
        if !data.is_empty() {
            return Err(invalid());
        }
        Ok(Request {
            method,
            target,
            protocol,
            scheme,
            server_name,
            server,
            peer,
            headers: self.headers.as_ptr(),
            header_count: self.headers.len(),
            body: self.body.as_ptr(),
            body_size: self.body.len(),
        })
    }
}

struct Host {
    socket: UnixStream,
    id: u64,
    input: Input,
    head: Vec<u8>,
    count: u16,
    no_body: bool,
}

fn send(socket: &mut UnixStream, id: u64, kind: u8, data: &[u8]) -> io::Result<()> {
    socket.write_all(&protocol::frame(id, kind, data.len())?)?;
    socket.write_all(data)
}

impl Host {
    fn new(socket: UnixStream) -> Self {
        Self {
            socket,
            id: 0,
            input: Input::default(),
            head: Vec::new(),
            count: 0,
            no_body: false,
        }
    }

    fn receive(&mut self) -> io::Result<Request> {
        // Release the previous request before blocking on the next one.
        self.input = Input::default();
        self.id = self.id.checked_add(1).ok_or_else(invalid)?;
        let mut head = [0; 14];
        self.socket.read_exact(&mut head)?;
        let (_, len) = protocol::parse_frame(head, self.id, &[protocol::REQUEST])?;
        let mut metadata = vec![0; len];
        self.socket.read_exact(&mut metadata)?;
        // PHP requires the decoded content length before request startup.
        loop {
            self.socket.read_exact(&mut head)?;
            let (kind, len) = protocol::parse_frame(
                head,
                self.id,
                &[protocol::REQUEST_DATA, protocol::REQUEST_END],
            )?;
            if kind == protocol::REQUEST_END {
                return self.input.request(&metadata);
            }
            let body = &mut self.input.body;
            let offset = body.len();
            if offset + len > REQUEST_BYTES as usize {
                return Err(invalid());
            }
            body.resize(offset + len, 0);
            self.socket.read_exact(&mut body[offset..])?;
        }
    }

    fn send_head(&mut self) -> io::Result<()> {
        if !self.head.is_empty() {
            self.head[2..4].copy_from_slice(&self.count.to_be_bytes());
            send(&mut self.socket, self.id, protocol::RESPONSE, &self.head)?;
            self.head.clear();
        }
        Ok(())
    }

    fn write(&mut self, data: &[u8]) -> io::Result<()> {
        self.send_head()?;
        if !self.no_body {
            for part in data.chunks(CHUNK) {
                send(&mut self.socket, self.id, protocol::RESPONSE_DATA, part)?;
            }
        }
        Ok(())
    }
}

unsafe extern "C" fn ready(ctx: *mut c_void) -> bool {
    let host = unsafe { &mut *ctx.cast::<Host>() };
    send(&mut host.socket, 0, protocol::READY, &[]).is_ok()
}

unsafe extern "C" fn next(ctx: *mut c_void, request: *mut Request) -> c_int {
    let host = unsafe { &mut *ctx.cast::<Host>() };
    match host.receive() {
        Ok(input) => {
            unsafe { request.write(input) };
            1
        }
        Err(_) => -1,
    }
}

unsafe extern "C" fn status(ctx: *mut c_void, code: c_int) -> bool {
    let host = unsafe { &mut *ctx.cast::<Host>() };
    if !(200..=599).contains(&code) || !host.head.is_empty() {
        return false;
    }
    host.no_body = matches!(code, 204 | 205 | 304);
    host.count = 0;
    host.head.extend_from_slice(&(code as u16).to_be_bytes());
    host.head.extend_from_slice(&[0, 0]);
    true
}

unsafe extern "C" fn header(
    ctx: *mut c_void,
    name: *const u8,
    n: usize,
    value: *const u8,
    v: usize,
) -> bool {
    let host = unsafe { &mut *ctx.cast::<Host>() };
    if host.head.is_empty()
        || host.count as usize >= MAX_HEADERS
        || n > MAX_METADATA
        || v > MAX_METADATA
        || host.head.len() + 8 + n + v > MAX_METADATA
    {
        return false;
    }
    field(&mut host.head, unsafe {
        std::slice::from_raw_parts(name, n)
    });
    field(&mut host.head, unsafe {
        std::slice::from_raw_parts(value, v)
    });
    host.count += 1;
    true
}

unsafe extern "C" fn chunk(ctx: *mut c_void, data: *const u8, length: usize) -> bool {
    let host = unsafe { &mut *ctx.cast::<Host>() };
    length == 0
        || host
            .write(unsafe { std::slice::from_raw_parts(data, length) })
            .is_ok()
}

unsafe extern "C" fn complete(ctx: *mut c_void, _exit_status: c_int) -> bool {
    // Even exit(23) can finish an HTTP response. Only the SAPI's completion
    // callback, after request shutdown, releases this worker for reuse.
    let host = unsafe { &mut *ctx.cast::<Host>() };
    host.send_head().is_ok() && send(&mut host.socket, host.id, protocol::RESPONSE_END, &[]).is_ok()
}

pub(super) fn serve(socket: UnixStream, path: &CStr, run: Run) -> c_int {
    let callbacks = Callbacks {
        ready,
        next,
        status,
        header,
        chunk,
        complete,
    };
    let mut host = Host::new(socket);
    unsafe { run(path.as_ptr(), &callbacks, (&raw mut host).cast()) }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::protocol::{REQUEST, REQUEST_DATA, REQUEST_END, request};

    fn metadata() -> Vec<u8> {
        request(
            "POST",
            "/x?name=a%2Bb",
            "http",
            "127.0.0.1:8000".parse().unwrap(),
            "[::1]:4000".parse().unwrap(),
            &[
                httparse::Header {
                    name: "Host",
                    value: b"[::1]:8000",
                },
                httparse::Header {
                    name: "Transfer-Encoding",
                    value: b"chunked",
                },
                httparse::Header {
                    name: "X-Test",
                    value: b"\xff",
                },
            ],
        )
    }

    #[test]
    fn rejects_incomplete_metadata_and_embedded_nuls() {
        let mut data = metadata();
        for end in 0..data.len() {
            assert!(Input::default().request(&data[..end]).is_err());
        }
        data.push(0);
        assert!(Input::default().request(&data).is_err());
        data.pop();
        *data.last_mut().unwrap() = 0;
        assert!(Input::default().request(&data).is_err());
    }

    #[test]
    fn response_callbacks_bound_headers_and_suppress_no_content() {
        let (mut client, socket) = UnixStream::pair().unwrap();
        let mut host = Host::new(socket);
        host.id = 1;
        let ctx = (&raw mut host).cast();
        let name = b"X-Test";
        let value = vec![b'a'; MAX_METADATA];
        // Same synchronous callback order and borrowed slices as web.c.
        unsafe {
            assert!(!status(ctx, 101));
            assert!(status(ctx, 204));
            assert!(!header(
                ctx,
                name.as_ptr(),
                name.len(),
                value.as_ptr(),
                value.len()
            ));
            assert!(header(ctx, name.as_ptr(), name.len(), value.as_ptr(), 1));
            assert!(chunk(ctx, value.as_ptr(), 1));
            assert!(complete(ctx, 23));
        }
        drop(host);
        let mut wire = Vec::new();
        client.read_to_end(&mut wire).unwrap();
        let mut head = vec![0, 204, 0, 1];
        field(&mut head, name);
        field(&mut head, b"a");
        let mut expected = protocol::frame(1, protocol::RESPONSE, head.len())
            .unwrap()
            .to_vec();
        expected.extend(head);
        expected.extend(protocol::frame(1, protocol::RESPONSE_END, 0).unwrap());
        assert_eq!(wire, expected);
    }

    #[test]
    fn callbacks_receive_decoded_bytes_and_preserve_order() {
        let (mut client, socket) = UnixStream::pair().unwrap();
        send(&mut client, 1, REQUEST, &metadata()).unwrap();
        send(&mut client, 1, REQUEST_DATA, b"a\0").unwrap();
        send(&mut client, 1, REQUEST_DATA, b"b").unwrap();
        send(&mut client, 1, REQUEST_END, &[]).unwrap();
        let mut host = Host::new(socket);
        let request = host.receive().unwrap();
        assert_eq!(request.server.port, 8000);
        assert_eq!(request.peer.port, 4000);
        assert_eq!(request.header_count, 2);
        // All pointers are backed by host.input until the next receive().
        unsafe {
            assert_eq!(CStr::from_ptr(request.server_name), c"::1");
            assert_eq!(CStr::from_ptr(request.target), c"/x?name=a%2Bb");
            assert_eq!(CStr::from_ptr((*request.headers).value), c"[::1]:8000");
            assert_eq!(
                CStr::from_ptr((*request.headers.add(1)).value).to_bytes(),
                b"\xff"
            );
            assert_eq!(
                std::slice::from_raw_parts(request.body, request.body_size),
                b"a\0b"
            );
        }
        send(&mut client, 1, REQUEST, &metadata()).unwrap();
        assert!(host.receive().is_err(), "repeated request ID");
    }
}

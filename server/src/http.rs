use crate::Config;
use crate::assets::Asset;
use crate::protocol::{self, CHUNK, MAX_HEADERS, REQUEST, REQUEST_DATA, REQUEST_END};
use crate::worker::{Exchange, Worker};
use axum::Extension;
use axum::body::{Body, Bytes};
use axum::extract::{Request, State};
use axum::handler::Handler;
use axum::http::{Method, StatusCode as Status, Version, header};
use axum::response::{IntoResponse, Response};
use futures_util::stream;
use http_body_util::BodyExt;
use hyper::server::conn::http1;
use hyper_util::rt::{TokioIo, TokioTimer};
use hyper_util::service::TowerToHyperService;
use std::io;
use std::net::SocketAddr;
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll, ready};
use std::time::Duration;
use tokio::io::{AsyncRead, ReadBuf};
use tokio::net::TcpListener;
use tokio::sync::Semaphore;
use tokio::time::{Instant, sleep, timeout_at};
use tower::ServiceBuilder;

const HEAD_BYTES: usize = 32 * 1024;
const CONNECTIONS: usize = 64;

struct Supervisor {
    config: Config,
    worker: Arc<tokio::sync::Mutex<Option<Worker>>>,
}

#[derive(Clone)]
struct Client {
    local: SocketAddr,
    peer: SocketAddr,
    deadline: Instant,
    prefix: Arc<Mutex<Vec<u8>>>,
}

pub async fn serve(listener: TcpListener, config: Config, worker: Worker) {
    let timeout = config.timeout;
    let state = Arc::new(Supervisor {
        config,
        worker: Arc::new(tokio::sync::Mutex::new(Some(worker))),
    });
    // A top-level Router would synthesize a zero Content-Length on HEAD
    // when the application's representation size is unknown.
    let app = dispatch.with_state(state);
    let slots = Arc::new(Semaphore::new(CONNECTIONS));
    loop {
        let permit = slots.clone().acquire_owned().await.unwrap();
        match listener.accept().await {
            Ok((socket, peer)) => {
                let Ok(local) = socket.local_addr() else {
                    continue;
                };
                let deadline = Instant::now() + timeout;
                let client = Client {
                    local,
                    peer,
                    deadline,
                    prefix: Arc::default(),
                };
                let service = ServiceBuilder::new()
                    .layer(Extension(client.clone()))
                    .service(app.clone());
                tokio::spawn(async move {
                    let _permit = permit;
                    let (read, write) = socket.into_split();
                    let io = tokio::io::join(Capture(read, client.prefix), write);
                    let connection = http1::Builder::new()
                        .keep_alive(false)
                        .timer(TokioTimer::new())
                        .header_read_timeout(timeout)
                        .max_headers(MAX_HEADERS)
                        .max_header_size(HEAD_BYTES)
                        .max_buf_size(HEAD_BYTES)
                        .serve_connection(TokioIo::new(io), TowerToHyperService::new(service));
                    // Bound blocked client writes too, allowing a short flush of a 504.
                    let _ = timeout_at(deadline + Duration::from_millis(100), connection).await;
                });
            }
            Err(e) => {
                eprintln!("phpc: accept: {e}");
                sleep(Duration::from_millis(100)).await;
            }
        }
    }
}

// Hyper groups same-name headers. Retain the bounded prefix of this single
// request so the worker can see interleaved pairs in their original order.
struct Capture(tokio::net::tcp::OwnedReadHalf, Arc<Mutex<Vec<u8>>>);

impl AsyncRead for Capture {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let start = buf.filled().len();
        ready!(Pin::new(&mut self.0).poll_read(cx, buf))?;
        let mut prefix = self.1.lock().unwrap();
        let data = &buf.filled()[start..];
        let n = data.len().min(HEAD_BYTES - prefix.len());
        prefix.extend_from_slice(&data[..n]);
        Poll::Ready(Ok(()))
    }
}

// Accept an origin-form target without decoding it. PHP must see the
// distinction between /a%2Fb and /a/b, repeated keys and a trailing '?'.
pub(super) fn valid_target(target: &str) -> bool {
    if !target.starts_with('/')
        || target
            .split_once('?')
            .map_or(target, |(path, _)| path)
            .contains("%00")
    {
        return false;
    }
    let mut bytes = target.bytes();
    while let Some(c) = bytes.next() {
        if c == b'%' {
            if !(0..2).all(|_| bytes.next().is_some_and(|b| b.is_ascii_hexdigit())) {
                return false;
            }
        } else if !c.is_ascii_alphanumeric() && !b"-._~!$&'()*+,;=:@/?[]".contains(&c) {
            return false;
        }
    }
    true
}

// Validate the full Host field and expose its name without the optional
// port or IPv6 brackets for the SAPI's SERVER_NAME.
pub(super) fn host_name(value: &[u8]) -> Option<&str> {
    let value = std::str::from_utf8(value).ok()?;
    let (host, suffix) = if let Some(ip) = value.strip_prefix('[') {
        let (ip, suffix) = ip.split_once(']')?;
        ip.parse::<std::net::Ipv6Addr>().ok()?;
        (ip, suffix)
    } else {
        let (host, suffix) = value.split_at(value.find(':').unwrap_or(value.len()));
        if host.is_empty()
            || !host
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"-._".contains(&c))
        {
            return None;
        }
        (host, suffix)
    };
    if !suffix.is_empty() {
        let port = suffix.strip_prefix(':')?;
        if !port.bytes().all(|c| c.is_ascii_digit()) {
            return None;
        }
        port.parse::<u16>().ok()?;
    }
    Some(host)
}

// Hyper can discard a duplicate length, or a length alongside chunked.
// Check the original pairs before a worker can observe any request bytes.
fn validate_headers(fields: &[httparse::Header<'_>], limit: u64) -> Result<(), Status> {
    let mut host = false;
    let mut chunked = false;
    let mut length = None;
    for field in fields {
        if field.name.eq_ignore_ascii_case("host") {
            if host || host_name(field.value).is_none() {
                return Err(Status::BAD_REQUEST);
            }
            host = true;
        } else if field.name.eq_ignore_ascii_case("content-length") {
            if length.is_some() {
                return Err(Status::BAD_REQUEST);
            }
            length = Some(protocol::content_length(field.value).ok_or(Status::BAD_REQUEST)?);
        } else if field.name.eq_ignore_ascii_case("transfer-encoding") {
            if chunked || !field.value.eq_ignore_ascii_case(b"chunked") {
                return Err(Status::BAD_REQUEST);
            }
            chunked = true;
        } else if field.name.eq_ignore_ascii_case("trailer") {
            return Err(Status::BAD_REQUEST);
        }
    }
    if !host || (chunked && length.is_some()) {
        return Err(Status::BAD_REQUEST);
    }
    if length.is_some_and(|len| len > limit) {
        return Err(Status::PAYLOAD_TOO_LARGE);
    }
    Ok(())
}

enum Route<'a> {
    Static(&'a Asset),
    Application(Vec<u8>),
}

fn route<'a>(client: &Client, request: &Request, config: &'a Config) -> Result<Route<'a>, Status> {
    if request.version() != Version::HTTP_11 {
        return Err(Status::HTTP_VERSION_NOT_SUPPORTED);
    }
    if request.method() == Method::CONNECT || request.headers().contains_key(header::UPGRADE) {
        return Err(Status::NOT_IMPLEMENTED);
    }
    let prefix = client.prefix.lock().unwrap();
    let mut fields = [httparse::EMPTY_HEADER; MAX_HEADERS];
    let mut raw = httparse::Request::new(&mut fields);
    if !matches!(raw.parse(&prefix), Ok(httparse::Status::Complete(_)))
        || raw.method != Some(request.method().as_str())
        || raw.version != Some(1)
    {
        return Err(Status::BAD_REQUEST);
    }
    let target = raw
        .path
        .filter(|s| valid_target(s))
        .ok_or(Status::BAD_REQUEST)?;
    validate_headers(raw.headers, config.request_bytes)?;
    if raw.headers.len() != request.headers().len() {
        return Err(Status::BAD_REQUEST);
    }
    if matches!(*request.method(), Method::GET | Method::HEAD)
        && let Some(asset) = config.assets.get(target)
    {
        return Ok(Route::Static(asset));
    }
    Ok(Route::Application(protocol::request(
        request.method().as_str(),
        target,
        client.local,
        client.peer,
        raw.headers,
    )))
}

async fn dispatch(
    State(state): State<Arc<Supervisor>>,
    Extension(client): Extension<Client>,
    request: Request,
) -> Response {
    match timeout_at(client.deadline, forward(&state, &client, request)).await {
        Ok(Ok(response)) => response,
        Ok(Err(status)) => status.into_response(),
        Err(_) => Status::GATEWAY_TIMEOUT.into_response(),
    }
}

async fn forward(
    state: &Supervisor,
    client: &Client,
    request: Request,
) -> Result<Response, Status> {
    let config = &state.config;
    let head_only = request.method() == Method::HEAD;
    let metadata = match route(client, &request, config)? {
        Route::Static(asset) => {
            upload(request.into_body(), config.request_bytes, None).await?;
            return Ok(asset.response(head_only));
        }
        Route::Application(metadata) => metadata,
    };
    let slot = state
        .worker
        .clone()
        .try_lock_owned()
        .map_err(|_| Status::SERVICE_UNAVAILABLE)?;
    let mut worker = Exchange::begin(slot, &config.worker, config.response_bytes)
        .await
        .map_err(bad_gateway)?;
    worker.send(REQUEST, &metadata).await.map_err(bad_gateway)?;
    upload(request.into_body(), config.request_bytes, Some(&mut worker)).await?;
    worker.send(REQUEST_END, &[]).await.map_err(bad_gateway)?;
    let head = worker.response(head_only).await.map_err(bad_gateway)?;
    let suppressed = head_only || matches!(head.status.as_u16(), 204 | 205 | 304);
    let body = if suppressed {
        // Hyper won't poll a suppressed body. Consume and validate END here.
        while let Some((_, next)) = worker.next().await.map_err(bad_gateway)? {
            worker = next;
        }
        Body::empty()
    } else {
        // Stream through END even for a known length. Hyper could otherwise
        // finish the response before the worker confirms success.
        let deadline = client.deadline;
        Body::from_stream(stream::try_unfold(worker, move |worker| async move {
            let frame = timeout_at(deadline, worker.next()).await??;
            Ok::<_, io::Error>(frame.map(|(data, next)| (Bytes::from(data), next)))
        }))
    };
    let mut response = Response::new(body);
    *response.status_mut() = head.status;
    for (name, value) in head.headers {
        if suppressed || name != header::CONTENT_LENGTH {
            response.headers_mut().append(name, value);
        }
    }
    Ok(response)
}

// Validate the full decoded body on static requests too, even though no
// worker needs its bytes. In particular a chunked GET can exceed the limit.
async fn upload(
    mut body: Body,
    mut remaining: u64,
    mut worker: Option<&mut Exchange>,
) -> Result<(), Status> {
    while let Some(frame) = body.frame().await {
        let data = frame
            .map_err(|_| Status::BAD_REQUEST)?
            .into_data()
            .map_err(|_| Status::BAD_REQUEST)?;
        remaining = remaining
            .checked_sub(data.len() as u64)
            .ok_or(Status::PAYLOAD_TOO_LARGE)?;
        if let Some(worker) = &mut worker {
            for chunk in data.chunks(CHUNK) {
                worker
                    .send(REQUEST_DATA, chunk)
                    .await
                    .map_err(bad_gateway)?;
            }
        }
    }
    Ok(())
}

fn bad_gateway(_: io::Error) -> Status {
    Status::BAD_GATEWAY
}

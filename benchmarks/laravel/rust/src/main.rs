use axum::body::{Body, to_bytes};
use axum::http::header::{CONNECTION, CONTENT_LENGTH, TRANSFER_ENCODING};
use laravel::config::Env;
use laravel::crypt::{Cipher, Encrypter};
use laravel::http::{Next, middleware};
use laravel::{Application, prelude::*};
use std::io::{self, Read, Write};
use std::time::Instant;
use tower::ServiceExt;
struct Pricing;
impl Pricing {
    fn total(&self, u: i64, q: i64) -> i64 {
        u * q
    }
}
fn adjust(n: i64) -> i64 {
    n + 99
}
#[middleware]
async fn currency(mut request: Request, next: Next) -> Response {
    request.extensions_mut().insert("EUR");
    next.run(request).await
}
async fn quote(request: Request) -> Json<serde_json::Value> {
    assert!(request.expects_json());
    Json(
        serde_json::json!({"currency":request.extension::<&'static str>().unwrap(),"total":adjust(Pricing.total(1200,3))}),
    )
}
#[tokio::main(flavor = "current_thread")]
async fn main() {
    let arg = std::env::args().nth(1).unwrap();
    let mut builder = Application::configure();
    if arg == "--pool" {
        let key = std::env::var("APP_KEY")
            .ok()
            .filter(|key| !key.is_empty())
            .unwrap_or_else(|| Encrypter::generate_key(Cipher::Aes256Cbc));
        builder = builder.replace_env(Env::from_iter([
            ("APP_ENV", "testing"),
            ("APP_DEBUG", "false"),
            ("APP_KEY", &key),
            ("SESSION_DRIVER", "memory"),
            ("CACHE_STORE", "memory"),
            ("QUEUE_CONNECTION", "sync"),
            ("OTEL_SDK_DISABLED", "true"),
        ]));
    }
    let app = builder
        .with_routing(|routes, _| {
            routes.web(|rt| {
                rt.get("/quote", quote).middleware(currency);
            });
        })
        .create();
    if let Err(error) = app.boot().await {
        if arg == "--pool" {
            std::process::exit(1);
        }
        panic!("{error}");
    }
    let router = app.into_router();
    if arg == "--pool" {
        if serve_pool(router).await.is_err() {
            std::process::exit(1);
        }
        return;
    }
    let n: usize = arg.parse().unwrap();
    let mut start = Instant::now();
    let mut last = None;
    for i in 0..=n {
        if i == 1 {
            start = Instant::now()
        }
        let res = router.clone().oneshot(quote_request()).await.unwrap();
        assert_eq!(res.status(), 200);
        last = Some(res);
    }
    eprintln!("{}", start.elapsed().as_nanos());
    println!(
        "{}",
        String::from_utf8(
            to_bytes(last.unwrap().into_body(), 4096)
                .await
                .unwrap()
                .to_vec()
        )
        .unwrap()
    );
}

fn quote_request() -> axum::http::Request<Body> {
    axum::http::Request::builder()
        .uri("/quote")
        .header("Host", "localhost")
        .header("Accept", "application/json")
        .body(Body::empty())
        .unwrap()
}

const POOL_REQUEST: &[u8] =
    b"GET /quote HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n\r\n";

async fn serve_pool(router: axum::Router) -> io::Result<()> {
    let mut input = io::stdin().lock().bytes();
    let mut out = io::BufWriter::new(io::stdout().lock());
    loop {
        for (i, &expected) in POOL_REQUEST.iter().enumerate() {
            match input.next().transpose()? {
                None if i == 0 => return Ok(()),
                Some(byte) if byte == expected => (),
                _ => return Err(io::ErrorKind::InvalidData.into()),
            }
        }

        let res = router.clone().oneshot(quote_request()).await.unwrap();
        if res.status() != 200 {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let (parts, body) = res.into_parts();
        let body = to_bytes(body, 4096).await.map_err(io::Error::other)?;
        out.write_all(b"HTTP/1.1 200 OK\r\n")?;
        for (name, value) in &parts.headers {
            if name == CONTENT_LENGTH || name == TRANSFER_ENCODING || name == CONNECTION {
                continue;
            }
            write!(out, "{name}: ")?;
            out.write_all(value.as_bytes())?;
            out.write_all(b"\r\n")?;
        }
        write!(out, "Content-Length: {}\r\n\r\n", body.len())?;
        out.write_all(&body)?;
        out.flush()?;
    }
}

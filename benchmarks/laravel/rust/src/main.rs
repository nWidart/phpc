use axum::body::{Body, to_bytes};
use laravel::http::{Next, middleware};
use laravel::{Application, prelude::*};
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
    let n: usize = std::env::args().nth(1).unwrap().parse().unwrap();
    let app = Application::configure()
        .with_routing(|routes, _| {
            routes.web(|rt| {
                rt.get("/quote", quote).middleware(currency);
            });
        })
        .create();
    app.boot().await.unwrap();
    let router = app.into_router();
    let mut start = Instant::now();
    let mut last = None;
    for i in 0..=n {
        if i == 1 {
            start = Instant::now()
        }
        let req = axum::http::Request::builder()
            .uri("/quote")
            .header("Host", "localhost")
            .header("Accept", "application/json")
            .body(Body::empty())
            .unwrap();
        let res = router.clone().oneshot(req).await.unwrap();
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

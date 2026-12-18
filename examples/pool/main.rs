//! Closed-loop pool driver. One independent client thread per process.
use phpc::pool::{Limits, Pool, Response};
use serde_json::{Value, json};
use std::collections::VecDeque;
use std::env;
use std::io::{self, Write};
use std::process::Command;
use std::sync::Barrier;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;
use std::time::{Duration, Instant};

const CYCLE: &[u8] = b"qsabqaqsbqebqsamqbsq";
fn case(code: u8) -> (&'static str, u16, &'static str) {
    match code {
        b'q' => ("/quote", 200, r#"{"currency":"EUR","total":3699}"#),
        b's' => ("/catalog/status", 200, r#"{"status":"ok"}"#),
        b'a' => ("/items/east/7", 200, r#"{"zone":"east","sku":"ID-7"}"#),
        b'b' => ("/items/west/0", 200, r#"{"zone":"west","sku":"ID-0"}"#),
        b'e' => (
            "/items/north/8",
            404,
            r#"{"message":"Case [north] not found on Backed Enum [Zone]."}"#,
        ),
        b'm' => (
            "/absent",
            404,
            r#"{"message":"The route absent could not be found."}"#,
        ),
        _ => unreachable!(),
    }
}

#[derive(Default)]
struct Client {
    cookies: String,
    visits: usize,
}

impl Client {
    fn request(&self, slot: usize, code: u8, returning: bool) -> Vec<u8> {
        let mut frame = format!(
            "GET {} HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n",
            case(code).0
        )
        .into_bytes();
        if returning {
            write!(frame, "X-Bench-Client: {slot}\r\n").unwrap();
            if !self.cookies.is_empty() {
                write!(frame, "Cookie: {}\r\n", self.cookies).unwrap();
            }
        }
        frame.extend_from_slice(b"\r\n");
        frame
    }

    fn check(&mut self, response: &Response, code: u8, returning: bool) -> io::Result<()> {
        let (_, status, expected) = case(code);
        let invalid = || io::Error::other(format!("invalid {} response", case(code).0));
        if response.status != status
            || (response.body != expected.as_bytes()
                && (status == 200
                    || serde_json::from_slice::<Value>(&response.body).ok()
                        != serde_json::from_str::<Value>(expected).ok()))
        {
            return Err(invalid());
        }
        let mut visit = None;
        let mut json = false;
        let mut cookies = [None, None];
        for (k, v) in &response.headers {
            match k.as_str() {
                "content-type" => json = v.split(';').next() == Some("application/json"),
                "x-bench-visit" if visit.is_none() => {
                    visit = Some(v.parse::<usize>().map_err(|_| invalid())?)
                }
                "x-bench-visit" => return Err(invalid()),
                "set-cookie" => {
                    let pair = v.split(';').next().unwrap();
                    let (key, value) = pair.split_once('=').ok_or_else(invalid)?;
                    let slot = match key {
                        "XSRF-TOKEN" => 0,
                        "laravel-session" => 1,
                        "laravel_session" if !returning => 1,
                        _ => return Err(invalid()),
                    };
                    if value.is_empty() || cookies[slot].replace(pair).is_some() {
                        return Err(invalid());
                    }
                }
                _ => {}
            }
        }
        if !json {
            return Err(invalid());
        }
        match (code, cookies) {
            (b'm', [None, None]) if visit.is_none() => {}
            (b'm', _) => return Err(invalid()),
            (_, [Some(a), Some(b)]) if returning => {
                self.visits += 1;
                if visit != Some(self.visits) {
                    return Err(invalid());
                }
                self.cookies = format!("{a}; {b}");
            }
            (_, [Some(_), Some(_)]) if visit.is_none() => {}
            _ => return Err(invalid()),
        }
        Ok(())
    }
}

struct Sample {
    start: Instant,
    replacement: Duration,
    end: Instant,
    times: Vec<(u64, u64)>,
}

struct Lane {
    index: usize,
    replace: Option<Command>,
    clients: [Client; 4],
    returning: bool,
    depth: usize,
}

impl Lane {
    fn run(
        &mut self,
        pool: &Pool,
        count: usize,
        warm: bool,
        gate: &Barrier,
        shared: Option<&AtomicUsize>,
    ) -> io::Result<Sample> {
        let mut pending = VecDeque::with_capacity(self.depth);
        let mut times = Vec::with_capacity(count);
        let mut next = 0;
        gate.wait();
        let start = Instant::now();
        // Only fresh clients can move between processes. Other lanes draw
        // from the same finite budget while this one waits for readiness.
        let replacement = if let Some(command) = self.replace.take() {
            pool.recycle(self.index, command)?;
            let probe = self.clients[0].request(0, b'q', false);
            let response = pool.try_submit(self.index, probe)?.wait()?;
            self.clients[0].check(&response, b'q', false)?;
            start.elapsed()
        } else {
            Duration::ZERO
        };
        loop {
            while pending.len() < self.depth {
                if let Some(budget) = shared {
                    if budget
                        .try_update(Ordering::Relaxed, Ordering::Relaxed, |n| n.checked_sub(1))
                        .is_err()
                    {
                        break;
                    }
                } else if next == count {
                    break;
                }
                let slot = next % 4;
                let code = if self.returning && !(warm && next < 4) {
                    CYCLE[next % CYCLE.len()]
                } else {
                    b'q'
                };
                let bytes = self.clients[slot].request(slot, code, self.returning);
                pending.push_back((slot, code, pool.try_submit(self.index, bytes)?));
                next += 1;
            }
            let Some((slot, code, ticket)) = pending.pop_front() else {
                break;
            };
            let response = ticket.wait()?;
            self.clients[slot].check(&response, code, self.returning)?;
            times.push((
                response.elapsed.as_nanos() as u64,
                response.queued.as_nanos() as u64,
            ));
        }
        Ok(Sample {
            start,
            replacement,
            end: Instant::now(),
            times,
        })
    }
}

fn round(pool: &Pool, lanes: &mut [Lane], requests: usize, warm: bool) -> io::Result<Vec<Sample>> {
    let gate = Barrier::new(lanes.len());
    let shared = lanes
        .iter()
        .any(|lane| lane.replace.is_some())
        .then(|| AtomicUsize::new(requests * lanes.len()));
    thread::scope(|scope| {
        let threads: Vec<_> = lanes
            .iter_mut()
            .map(|lane| scope.spawn(|| lane.run(pool, requests, warm, &gate, shared.as_ref())))
            .collect();
        threads
            .into_iter()
            .map(|task| task.join().unwrap())
            .collect()
    })
}

fn stats(mut values: Vec<u64>) -> Value {
    values.sort_unstable();
    let percentile = |p: usize| values[(p * values.len()).div_ceil(100) - 1];
    json!({"p50":percentile(50),"p95":percentile(95),"p99":percentile(99),"max":values.last().unwrap(),
        "over_2ms":values.iter().filter(|&&n|n>2_000_000).count()})
}

fn run() -> Result<Value, Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [path, mode, workers, window, queue, requests, rounds] = args.as_slice() else {
        return Err("usage: pool EXECUTABLE fresh|returning|recycle WORKERS WINDOW QUEUE REQUESTS_PER_WORKER ROUNDS".into());
    };
    let recycle = mode == "recycle";
    let returning = match mode.as_str() {
        "returning" => true,
        "fresh" | "recycle" => false,
        _ => return Err("invalid workload".into()),
    };
    let workers = workers.parse::<usize>()?;
    let window = window.parse::<usize>()?;
    let queue = queue.parse::<usize>()?;
    let requests = requests.parse::<usize>()?;
    let rounds = rounds.parse::<usize>()?;
    if !(1..=32).contains(&workers)
        || !(1..=4).contains(&window)
        || queue > 4 - window
        || !(1..=100).contains(&rounds)
        || !(20..=100_000).contains(&requests)
        || !requests.is_multiple_of(20)
        || workers * requests * rounds > 5_000_000
    {
        return Err("expected 1..32 workers, 1..4 outstanding per worker, 1..100 rounds, 20..100000 requests in multiples of 20, at most 5M total".into());
    }
    let dir = tempfile::tempdir()?;
    let key = env::var("APP_KEY")?;
    let cache = env::var_os("PHPC_POOL_CACHE")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|| dir.path().to_owned())
        .canonicalize()?;
    let path = std::fs::canonicalize(path)?;
    let mut logs = Vec::new();
    for _ in 0..workers {
        logs.push(tempfile::tempfile()?);
    }
    let command = |i: usize, generation: usize| {
        let mut cmd = Command::new(&path);
        cmd.env_clear()
            .env("PATH", "")
            .env("TMPDIR", &cache)
            .env("APP_KEY", &key)
            .env("APP_ENV", "testing")
            .env("APP_DEBUG", "false")
            .env("LOG_CHANNEL", "stderr")
            .env("GOMAXPROCS", "1")
            .env(
                "PHPC_STATE_DIR",
                dir.path().join(format!("{i}-{generation}")),
            )
            .current_dir(dir.path())
            .stderr(logs[i].try_clone().unwrap())
            .arg(if returning { "--returning" } else { "--pool" });
        cmd
    };
    let launch = Instant::now();
    let pool = Pool::spawn(
        Limits {
            workers,
            window,
            queue,
            timeout: Duration::from_secs(30),
        },
        |i| command(i, 0),
    )?;
    let mut lanes: Vec<_> = (0..workers)
        .map(|index| Lane {
            index,
            replace: None,
            clients: Default::default(),
            returning,
            depth: window + queue,
        })
        .collect();
    round(&pool, &mut lanes, 40, true)?;
    let warmup = launch.elapsed();
    let mut samples = Vec::new();
    let mut times = Vec::new();
    let mut elapsed = Duration::ZERO;
    for index in 0..rounds {
        if recycle {
            let slot = index % workers;
            lanes[slot].replace = Some(command(slot, index + 1));
        }
        let group = round(&pool, &mut lanes, requests, false)?;
        let wall = group.iter().map(|s| s.end).max().unwrap()
            - group.iter().map(|s| s.start).min().unwrap();
        let readiness = group.iter().map(|s| s.replacement).max().unwrap();
        let per_worker: Vec<_> = group.iter().map(|s| s.times.len()).collect();
        elapsed += wall;
        let batch: Vec<_> = group.into_iter().flat_map(|s| s.times).collect();
        if batch.len() != requests * workers {
            return Err("incomplete round".into());
        }
        samples.push(json!({"wall_ns":wall.as_nanos(),"replacement_ready_ns":readiness.as_nanos(),"per_worker":per_worker,"rps":batch.len() as f64/wall.as_secs_f64(),
            "latency_ns":stats(batch.iter().map(|t|t.0).collect()),"queue_ns":stats(batch.iter().map(|t|t.1).collect())}));
        times.extend(batch);
    }
    pool.finish()?;
    for log in logs {
        if log.metadata()?.len() != 0 {
            return Err("unexpected worker stderr".into());
        }
    }
    Ok(
        json!({"mode":mode,"workers":workers,"window":window,"queue":queue,"requests":times.len(),
        "startup_and_warm_ns":warmup.as_nanos(),"rounds":samples,"rps":times.len() as f64/elapsed.as_secs_f64(),
        "latency_ns":stats(times.iter().map(|t|t.0).collect()),"queue_ns":stats(times.iter().map(|t|t.1).collect())}),
    )
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    println!("{}", run()?);
    Ok(())
}

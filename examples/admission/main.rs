//! Private receiver for benchmarks/laravel/admission.py. The independent
//! producer only sends scheduled client IDs. Cookie jars stay in this process.
mod client;

use client::Client;
use phpc::pool::{Limits, Pending, Pool, Response, Session};
use serde_json::{Value, json};
use std::env;
use std::io::{self, BufRead, Read, Write};
use std::path::Path;
use std::process::Command;
use std::time::{Duration, Instant};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const WARM: usize = 18;
const SECOND: u64 = 1_000_000_000;
const TARGET: u64 = 2_000_000;

fn clock() -> io::Result<u64> {
    let mut time = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    // SAFETY: time is writable and the producer uses the same POSIX clock.
    if unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut time) } != 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(time.tv_sec as u64 * SECOND + time.tv_nsec as u64)
}

fn number(reader: &mut impl Read) -> io::Result<u64> {
    let mut data = [0; 8];
    reader.read_exact(&mut data)?;
    Ok(u64::from_le_bytes(data))
}

fn stats(mut values: Vec<u64>) -> Value {
    if values.is_empty() {
        return Value::Null;
    }
    values.sort_unstable();
    let p = |rank: usize| values[(rank * values.len()).div_ceil(100) - 1];
    json!({"p50":p(50),"p95":p(95),"p99":p(99),"max":p(100),
        "over_2ms":values.iter().filter(|&&n|n>TARGET).count()})
}

#[derive(Default)]
struct User {
    auth: Client,
    session: Session,
    busy: bool,
}

struct Job {
    id: usize,
    due: u64,
    admitted: u64,
    ticket: Pending,
}

#[derive(Default)]
struct Report {
    stale: usize,
    busy: usize,
    full: usize,
    peak: usize,
    steps: [usize; 6],
    per_worker: Vec<usize>,
    late: Vec<u64>,
    ingress: Vec<u64>,
    queue: Vec<u64>,
    latency: Vec<u64>,
    last: u64,
}

impl Report {
    fn check(
        &mut self,
        user: &mut User,
        due: u64,
        admitted: u64,
        response: Response,
    ) -> Result<()> {
        self.steps[user.auth.step()] += 1;
        user.auth.check(&response)?;
        user.busy = false;
        if user.auth.step() == 0 {
            user.session = Session::default();
        }
        let end = admitted + response.elapsed.as_nanos() as u64;
        self.last = self.last.max(end);
        self.latency.push(end - due);
        self.queue.push(response.queued.as_nanos() as u64);
        Ok(())
    }

    fn worker_times(&self, dir: &Path) -> Result<Value> {
        let mut wall = Vec::new();
        let mut cpu = Vec::new();
        for (i, &count) in self.per_worker.iter().enumerate() {
            let bytes = std::fs::read(dir.join(format!("state-{i}/timings.bin")))?;
            if bytes.len() != (count + WARM) * 32 {
                return Err("worker sample count mismatch".into());
            }
            for bytes in &bytes.as_chunks::<32>().0[WARM..] {
                let mut record = bytes.as_slice();
                let elapsed = number(&mut record)? + number(&mut record)? + number(&mut record)?;
                let used = number(&mut record)?;
                if elapsed == 0 || used > 60 * SECOND {
                    return Err("invalid worker timing".into());
                }
                wall.push(elapsed);
                cpu.push(used);
            }
        }
        Ok(json!({"wall":stats(wall),"cpu":stats(cpu)}))
    }
}

struct Config {
    limits: Limits,
    clients: usize,
    adaptive: bool,
    offers: u64,
    rate: u64,
    burst: u64,
}

fn receive(pool: &Pool, cfg: &Config) -> Result<(Report, u64)> {
    let mut users: Vec<User> = (0..cfg.clients).map(|_| User::default()).collect();
    let workers = cfg.limits.workers;
    let capacity = workers * (1 + cfg.limits.queue);
    let mut jobs: Vec<Job> = Vec::with_capacity(capacity);
    let mut report = Report {
        per_worker: vec![0; workers],
        ..Report::default()
    };
    let mut input = io::stdin().lock();
    // Map the pool reader's Instant to the producer clock once. Measuring
    // when the next arrival polls this ticket would inflate burst latency.
    let start = Instant::now();
    let anchor = clock()?;
    println!("ready");
    io::stdout().flush()?;
    let origin = number(&mut input)?;
    let mut next = 0;
    while !input.fill_buf()?.is_empty() {
        let seq = number(&mut input)?;
        let id = usize::try_from(number(&mut input)?)?;
        let sent = number(&mut input)?;
        if seq < next || seq >= cfg.offers || id >= users.len() {
            return Err("invalid arrival sequence".into());
        }
        next = seq + 1;
        let due = origin + (seq / cfg.burst * cfg.burst) * SECOND / cfg.rate;
        if sent < due || sent > clock()? {
            return Err("inconsistent producer clock".into());
        }
        report.late.push(sent - due);

        // Only scan the bounded set of active tickets. No waiting on a
        // specific worker, even if it is the oldest or the session owner.
        for i in (0..jobs.len()).rev() {
            if let Some(response) = jobs[i].ticket.try_wait()? {
                let job = jobs.swap_remove(i);
                report.check(&mut users[job.id], job.due, job.admitted, response)?;
            }
        }
        let user = &mut users[id];
        let now = clock()?;
        report.ingress.push(now - sent);
        if now - due > TARGET {
            report.stale += 1;
            continue;
        }
        if user.busy {
            report.busy += 1;
            continue;
        }
        if jobs.len() == capacity {
            report.full += 1;
            continue;
        }
        let frame = user.auth.request();
        let result = if cfg.adaptive {
            pool.try_schedule(&mut user.session, frame)
        } else {
            pool.try_submit(id % workers, frame)
        };
        match result {
            Ok(ticket) => {
                let worker = user.session.worker().unwrap_or(id % workers);
                let admitted = anchor + (ticket.submitted() - start).as_nanos() as u64;
                user.busy = true;
                report.per_worker[worker] += 1;
                jobs.push(Job {
                    id,
                    due,
                    admitted,
                    ticket,
                });
                report.peak = report.peak.max(jobs.len());
            }
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => report.full += 1,
            Err(e) => return Err(e.into()),
        }
    }
    for job in jobs {
        report.check(
            &mut users[job.id],
            job.due,
            job.admitted,
            job.ticket.wait()?,
        )?;
    }
    let elapsed = (cfg.offers * SECOND / cfg.rate).max(report.last.saturating_sub(origin));
    Ok((report, elapsed))
}

fn run() -> Result<Value> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [path, policy, workers, queue, clients, offers, rate, burst] = args.as_slice() else {
        return Err("use benchmarks/laravel/admission.py to drive this example".into());
    };
    let cfg = Config {
        limits: Limits {
            workers: workers.parse()?,
            window: 1,
            queue: queue.parse()?,
            timeout: Duration::from_secs(60),
        },
        adaptive: match policy.as_str() {
            "least" => true,
            "fixed" => false,
            _ => return Err("invalid policy".into()),
        },
        clients: clients.parse()?,
        offers: offers.parse()?,
        rate: rate.parse()?,
        burst: burst.parse()?,
    };
    if !(1..=4096).contains(&cfg.clients)
        || !(1..=18000).contains(&cfg.offers)
        || !(1..=1_000_000).contains(&cfg.rate)
        || !(1..=cfg.offers).contains(&cfg.burst)
    {
        return Err("invalid admission limits".into());
    }
    let path = std::fs::canonicalize(path)?;
    let dir = tempfile::tempdir()?;
    let key = env::var("APP_KEY")?;
    let cache = std::fs::canonicalize(env::var("PHPC_POOL_CACHE")?)?;
    let log = tempfile::tempfile()?;
    let pool = Pool::spawn(cfg.limits, |i| {
        let mut cmd = Command::new(&path);
        cmd.env_clear()
            .env("PATH", "")
            .env("TMPDIR", &cache)
            .env("APP_KEY", &key)
            .env("APP_ENV", "probe")
            .env("APP_DEBUG", "false")
            .env("LOG_CHANNEL", "stderr")
            .env("PHPC_STATE_DIR", dir.path().join(format!("state-{i}")))
            .current_dir(dir.path())
            .stderr(log.try_clone().unwrap())
            .arg("--auth-timed");
        cmd
    })?;
    let mut warm: Vec<Client> = (0..cfg.limits.workers).map(|_| Client::default()).collect();
    for _ in 0..WARM {
        let tickets = warm
            .iter()
            .enumerate()
            .map(|(i, auth)| pool.try_submit(i, auth.request()))
            .collect::<io::Result<Vec<_>>>()?;
        for (auth, ticket) in warm.iter_mut().zip(tickets) {
            auth.check(&ticket.wait()?)?;
        }
    }
    let (report, elapsed) = receive(&pool, &cfg)?;
    pool.finish()?;
    if log.metadata()?.len() != 0 {
        return Err("unexpected worker stderr".into());
    }
    let worker = report.worker_times(dir.path())?;
    let accepted = report.latency.len();
    let timely = report.latency.iter().filter(|&&n| n <= TARGET).count();
    let rps = |n: usize| n as f64 * SECOND as f64 / elapsed as f64;
    Ok(
        json!({"received":report.late.len(),"stale":report.stale,"busy":report.busy,"full":report.full,
        "validated":accepted,"within_2ms":timely,"elapsed_ns":elapsed,"rps":rps(accepted),"goodput":rps(timely),
        "peak":report.peak,"per_worker":report.per_worker,"steps":report.steps,"worker_ns":worker,
        "producer_late_ns":stats(report.late),"ingress_ns":stats(report.ingress),
        "queue_ns":stats(report.queue),"scheduled_ns":stats(report.latency)}),
    )
}

fn main() -> Result<()> {
    println!("{}", run()?);
    Ok(())
}

//! Private receiver for benchmarks/laravel/admission.py. The independent
//! producer only sends scheduled client IDs. Cookie jars stay in this process.
mod client;

use client::Client;
use phpc::pool::{AdaptiveDeadline, Limits, Pending, Pool, Response, Session};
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
    previous: Option<usize>,
}

struct Job {
    id: usize,
    worker: usize,
    due: u64,
    admitted: u64,
    ticket: Pending,
}

#[derive(Default)]
struct Report {
    adaptive: Option<AdaptiveDeadline>,
    budgets: Vec<u64>,
    stale: usize,
    deadline_rejected: usize,
    expired: usize,
    transfers: usize,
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
        worker: usize,
        outcome: io::Result<Response>,
    ) -> Result<()> {
        user.busy = false;
        let response = match outcome {
            Ok(response) => response,
            Err(e) if e.kind() == io::ErrorKind::TimedOut => {
                self.expired += 1;
                return Ok(());
            }
            Err(e) => return Err(e.into()),
        };
        self.per_worker[worker] += 1;
        if user.previous.is_some_and(|last| last != worker) {
            self.transfers += 1;
        }
        self.steps[user.auth.step()] += 1;
        user.auth.check(&response)?;
        if let Some(policy) = &mut self.adaptive {
            policy.observe(&response);
        }
        user.previous = (user.auth.step() != 0).then_some(worker);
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

#[derive(PartialEq)]
enum Policy {
    Fixed,
    Least,
    File,
    Shared,
    Memory,
}

struct Config {
    limits: Limits,
    clients: usize,
    policy: Policy,
    dispatch_us: Option<u64>,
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
        adaptive: cfg
            .dispatch_us
            .is_none()
            .then(|| AdaptiveDeadline::new(Duration::from_nanos(TARGET))),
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
            let outcome = match jobs[i].ticket.try_wait() {
                Ok(None) => continue,
                Ok(Some(response)) => Ok(response),
                Err(e) => Err(e),
            };
            let job = jobs.swap_remove(i);
            report.check(
                &mut users[job.id],
                job.due,
                job.admitted,
                job.worker,
                outcome,
            )?;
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
        if user.auth.step() == 0 {
            user.session = if matches!(cfg.policy, Policy::Shared | Policy::Memory) {
                Session::shared()
            } else {
                Session::default()
            };
        }
        let budget = match &report.adaptive {
            Some(policy) => {
                let budget = policy.budget();
                report.budgets.push(budget.as_nanos() as u64);
                budget
            }
            None => Duration::from_micros(cfg.dispatch_us.unwrap()),
        };
        let deadline = if budget.is_zero() {
            None
        } else {
            // Reserve the remainder of the 2 ms target for PHP and transport.
            // Base the budget on the producer's slot, never receiver wakeup.
            let offset = due.checked_sub(anchor).ok_or("invalid arrival origin")?;
            Some(start + Duration::from_nanos(offset) + budget)
        };
        let result = match (cfg.policy == Policy::Fixed, deadline) {
            (true, None) => pool.try_submit(id % workers, frame),
            (true, Some(t)) => pool.try_submit_until(id % workers, frame, t),
            (false, None) => pool.try_schedule(&mut user.session, frame),
            (false, Some(t)) => pool.try_schedule_until(&mut user.session, frame, t),
        };
        match result {
            Ok(ticket) => {
                let worker = user.session.worker().unwrap_or(id % workers);
                let admitted = anchor + (ticket.submitted() - start).as_nanos() as u64;
                user.busy = true;
                jobs.push(Job {
                    id,
                    worker,
                    due,
                    admitted,
                    ticket,
                });
                report.peak = report.peak.max(jobs.len());
            }
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => report.full += 1,
            Err(e) if e.kind() == io::ErrorKind::TimedOut => report.deadline_rejected += 1,
            Err(e) => return Err(e.into()),
        }
    }
    for job in jobs {
        report.check(
            &mut users[job.id],
            job.due,
            job.admitted,
            job.worker,
            job.ticket.wait(),
        )?;
    }
    let elapsed = (cfg.offers * SECOND / cfg.rate).max(report.last.saturating_sub(origin));
    Ok((report, elapsed))
}

fn run() -> Result<Value> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [
        path,
        policy,
        workers,
        queue,
        clients,
        offers,
        rate,
        burst,
        dispatch,
    ] = args.as_slice()
    else {
        return Err("use benchmarks/laravel/admission.py to drive this example".into());
    };
    let cfg = Config {
        limits: Limits {
            workers: workers.parse()?,
            window: 1,
            queue: queue.parse()?,
            timeout: Duration::from_secs(60),
        },
        dispatch_us: if dispatch == "adaptive" {
            None
        } else {
            Some(dispatch.parse()?)
        },
        policy: match policy.as_str() {
            "least" => Policy::Least,
            "fixed" => Policy::Fixed,
            "file" => Policy::File,
            "shared" => Policy::Shared,
            "memory" => Policy::Memory,
            _ => return Err("invalid policy".into()),
        },
        clients: clients.parse()?,
        offers: offers.parse()?,
        rate: rate.parse()?,
        burst: burst.parse()?,
    };
    if cfg.dispatch_us.is_some_and(|us| us > 2000)
        || !(1..=4096).contains(&cfg.clients)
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
    let memory = cfg.policy == Policy::Memory;
    let sessions = if memory {
        std::fs::canonicalize(env::var("PHPC_SESSION_DIR")?)?
    } else {
        dir.path().join("sessions")
    };
    let file = matches!(cfg.policy, Policy::File | Policy::Shared);
    if file {
        use std::os::unix::fs::DirBuilderExt;
        std::fs::DirBuilder::new().mode(0o700).create(&sessions)?;
    }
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
        if memory {
            cmd.env("PHPC_SESSION_MEMORY", "1");
        }
        if file || memory {
            cmd.env("PHPC_SESSION_DIR", &sessions);
        }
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
    if file && std::fs::read_dir(&sessions)?.next().transpose()?.is_none() {
        return Err("worker did not persist shared sessions".into());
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
        "deadline_rejected":report.deadline_rejected,"expired":report.expired,"transfers":report.transfers,
        "validated":accepted,"within_2ms":timely,"elapsed_ns":elapsed,"rps":rps(accepted),"goodput":rps(timely),
        "peak":report.peak,"per_worker":report.per_worker,"steps":report.steps,"worker_ns":worker,
        "adaptive_budget_ns":stats(report.budgets),
        "producer_late_ns":stats(report.late),"ingress_ns":stats(report.ingress),
        "queue_ns":stats(report.queue),"scheduled_ns":stats(report.latency)}),
    )
}

fn main() -> Result<()> {
    println!("{}", run()?);
    Ok(())
}

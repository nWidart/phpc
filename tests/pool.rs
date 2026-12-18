#![cfg(unix)]
use phpc::pool::{Limits, Pool};
use std::io::ErrorKind;
use std::process::Command;
use std::time::{Duration, Instant};

fn php(code: &str) -> Command {
    let mut child = Command::new("php");
    child.args(["-n", "-r", code]);
    child
}
fn limits() -> Limits {
    Limits {
        workers: 1,
        window: 2,
        queue: 1,
        timeout: Duration::from_secs(3),
    }
}
const ECHO: &str = r#"
$i=0;
while ($s=fgets(STDIN)) {
    $body = getmypid().":".(++$i).":".trim($s);
    echo "HTTP/1.1 200 OK\r\nContent-Length: ".strlen($body)."\r\n\r\n".$body;
}
"#;

#[test]
fn workers_have_independent_state_and_drain_on_finish() {
    let pool = Pool::spawn(
        Limits {
            workers: 2,
            ..limits()
        },
        |_| php(ECHO),
    )
    .unwrap();
    let a = pool.try_submit(0, b"one\n".to_vec()).unwrap();
    let b = pool.try_submit(1, b"two\n".to_vec()).unwrap();
    drop(pool.try_submit(0, b"discard\n".to_vec()).unwrap());
    let c = pool.try_submit(0, b"three\n".to_vec()).unwrap();
    pool.finish().unwrap();
    let a = String::from_utf8(a.wait().unwrap().body).unwrap();
    let b = String::from_utf8(b.wait().unwrap().body).unwrap();
    let c = String::from_utf8(c.wait().unwrap().body).unwrap();
    let pid = a.split_once(':').unwrap().0;
    assert_ne!(pid, b.split_once(':').unwrap().0);
    assert!(a.ends_with(":1:one") && b.ends_with(":1:two"));
    assert_eq!(c, format!("{pid}:3:three"));
}

#[test]
fn admission_bounds_include_active_and_waiting_work() {
    // Hold the first two requests until the caller explicitly opens the gate.
    let dir = tempfile::tempdir().unwrap();
    let gate = dir.path().join("ready");
    let script = r#"
    $a=fgets(STDIN);
    $b=fgets(STDIN);
    file_put_contents($argv[1], 'waiting');
    while(!file_exists($argv[2])) usleep(1000);
    $read=[STDIN]; $write=$except=null;
    if(stream_select($read,$write,$except,0,0)!==0)exit(4);
    echo str_repeat("HTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\na",2);
    if(fgets(STDIN)!=="c\n")exit(5);
    echo "HTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\nc";
    // Stay alive until finish() closes the request stream, like a real worker.
    if(fgets(STDIN)!==false || !feof(STDIN))exit(6);
    "#;
    let marker = dir.path().join("waiting");
    let pool = Pool::spawn(limits(), |_| {
        let mut cmd = php(script);
        cmd.arg(&marker).arg(&gate);
        cmd
    })
    .unwrap();
    let first = pool.try_submit(0, b"a\n".to_vec()).unwrap();
    std::thread::sleep(Duration::from_millis(40));
    let jobs = [
        first,
        pool.try_submit(0, b"b\n".to_vec()).unwrap(),
        pool.try_submit(0, b"c\n".to_vec()).unwrap(),
    ];
    let start = Instant::now();
    while !marker.exists() {
        assert!(start.elapsed() < Duration::from_secs(2));
        std::thread::sleep(Duration::from_millis(1));
    }
    assert_eq!(
        pool.try_submit(0, b"d\n".to_vec()).err().unwrap().kind(),
        ErrorKind::WouldBlock
    );
    // The third request cannot reach the socket before the gate opens, so its
    // queue time covers at least the wait since its own submission. Comparing
    // with the first request's queue time instead depends on worker startup.
    let waited = jobs[2].submitted().elapsed();
    std::fs::write(gate, b"").unwrap();
    let replies: Vec<_> = jobs.into_iter().map(|j| j.wait().unwrap()).collect();
    assert_eq!(replies[2].body, b"c");
    assert!(replies[2].queued >= waited);
    pool.finish().unwrap();
}

#[test]
fn malformed_frames_and_stalls_are_terminal_and_never_replayed() {
    for s in [
        "Content-Length: 3\\r\\n\\r\\nx",
        "Content-Length: 1\\r\\nContent-Length: 1\\r\\n\\r\\nx",
        "Transfer-Encoding: chunked\\r\\nContent-Length: 0\\r\\n\\r\\n",
        "Content-Length: 65537\\r\\n\\r\\n",
        "X: y\\r\\n\\r\\n",
        "Content-Length: 0\\n\\n",
        "",
    ] {
        let start = Instant::now();
        let pool = Pool::spawn(
            Limits {
                timeout: Duration::from_millis(400),
                ..limits()
            },
            |_| {
                if s.is_empty() {
                    php("fgets(STDIN);sleep(10);")
                } else {
                    php(&format!(r#"fgets(STDIN); echo "HTTP/1.1 200 OK\r\n{s}";"#))
                }
            },
        )
        .unwrap();
        let first = pool.try_submit(0, vec![10]).unwrap();
        let next = pool.try_submit(0, vec![10]).unwrap();
        assert!(first.wait().is_err());
        assert!(next.wait().is_err());
        assert!(pool.finish().is_err());
        assert!(start.elapsed() < Duration::from_secs(3));
    }
}

#[test]
fn invalid_limits_and_frames_never_reach_a_worker() {
    for invalid in [
        Limits {
            workers: 0,
            ..limits()
        },
        Limits {
            workers: 33,
            ..limits()
        },
        Limits {
            queue: 65,
            ..limits()
        },
        Limits {
            window: 0,
            ..limits()
        },
        Limits {
            window: 9,
            ..limits()
        },
        Limits {
            timeout: Duration::ZERO,
            ..limits()
        },
    ] {
        assert!(Pool::spawn(invalid, |_| panic!()).is_err());
    }
    let pool = Pool::spawn(limits(), |_| php(ECHO)).unwrap();
    assert!(pool.try_submit(1, vec![1]).is_err());
    assert!(pool.try_submit(0, vec![]).is_err());
    assert!(pool.try_submit(0, vec![0; 16385]).is_err());
    pool.finish().unwrap();
}

#[test]
fn broken_peer_does_not_cancel_healthy_drain() {
    let pool = Pool::spawn(
        Limits {
            workers: 2,
            ..limits()
        },
        |i| {
            if i == 0 {
                php("fgets(STDIN);exit(1);")
            } else {
                php(&format!("usleep(150000);{ECHO}"))
            }
        },
    )
    .unwrap();
    let bad = pool.try_submit(0, vec![10]).unwrap();
    let good = pool.try_submit(1, b"survivor\n".to_vec()).unwrap();
    assert!(bad.wait().is_err());
    assert!(pool.finish().is_err());
    assert!(good.wait().unwrap().body.ends_with(b":1:survivor"));
}

#[test]
fn dropping_idle_worker_does_not_wait_for_ignored_eof() {
    let pool = Pool::spawn(limits(), |_| php("sleep(10);")).unwrap();
    let start = Instant::now();
    drop(pool);
    assert!(start.elapsed() < Duration::from_secs(2));
}

#[test]
fn recycle_drains_the_old_generation_and_preserves_siblings() {
    let pool = Pool::spawn(
        Limits {
            workers: 2,
            ..limits()
        },
        |_| php(ECHO),
    )
    .unwrap();
    let first = pool.try_submit(0, b"one\n".to_vec()).unwrap();
    let discarded = pool.try_submit(0, b"discard\n".to_vec()).unwrap();
    let last = pool.try_submit(0, b"last\n".to_vec()).unwrap();
    let sibling = pool.try_submit(1, b"other\n".to_vec()).unwrap();
    drop(discarded);
    pool.recycle(0, php(ECHO)).unwrap();
    let fresh = pool.try_submit(0, b"new\n".to_vec()).unwrap();
    let next = pool.try_submit(1, b"next\n".to_vec()).unwrap();
    pool.finish().unwrap();
    let body =
        |ticket: phpc::pool::Pending| String::from_utf8(ticket.wait().unwrap().body).unwrap();
    let first = body(first);
    let sibling = body(sibling);
    let fresh = body(fresh);
    assert_eq!(body(last), first.replace(":1:one", ":3:last"));
    assert_eq!(body(next), sibling.replace(":1:other", ":2:next"));
    assert!(fresh.ends_with(":1:new"));
    assert_ne!(fresh.split(':').next(), first.split(':').next());
}

#[test]
fn failed_recycling_requires_explicit_recovery() {
    let pool = Pool::spawn(limits(), |_| php("fgets(STDIN); exit(7);")).unwrap();
    assert_eq!(
        pool.recycle(9, php(ECHO)).unwrap_err().kind(),
        ErrorKind::InvalidInput
    );
    let failed = pool.try_submit(0, vec![10]).unwrap();
    assert!(pool.recycle(0, php(ECHO)).is_err());
    assert!(failed.wait().is_err());
    assert_eq!(
        pool.try_submit(0, vec![10]).err().unwrap().kind(),
        ErrorKind::BrokenPipe
    );
    assert!(
        pool.recycle(0, Command::new("/no/such/phpc/worker"))
            .is_err()
    );
    assert!(pool.try_submit(0, vec![10]).is_err());
    pool.recycle(0, php(ECHO)).unwrap();
    let next = pool.try_submit(0, b"again\n".to_vec()).unwrap();
    pool.finish().unwrap();
    assert!(next.wait().unwrap().body.ends_with(b":1:again"));
}

#[test]
fn recycling_one_slot_does_not_block_another() {
    let dir = tempfile::tempdir().unwrap();
    let draining = dir.path().join("draining");
    let gate = dir.path().join("release");
    let pool = Pool::spawn(
        Limits {
            workers: 2,
            ..limits()
        },
        |i| {
            if i == 1 {
                return php(ECHO);
            }
            let mut cmd = php(r#"
            while(fgets(STDIN)!==false) exit(3);
            touch($argv[1]);
            while (!file_exists($argv[2])) usleep(1000);
        "#);
            cmd.arg(&draining).arg(&gate);
            cmd
        },
    )
    .unwrap();
    std::thread::scope(|scope| {
        let retired = scope.spawn(|| pool.recycle(0, php(ECHO)));
        let start = Instant::now();
        while !draining.exists() {
            assert!(start.elapsed() < Duration::from_secs(2));
            std::thread::sleep(Duration::from_millis(1));
        }
        assert_eq!(
            pool.try_submit(0, vec![10]).err().unwrap().kind(),
            ErrorKind::WouldBlock
        );
        assert_eq!(
            pool.recycle(0, php(ECHO)).unwrap_err().kind(),
            ErrorKind::WouldBlock
        );
        let live = pool
            .try_submit(1, b"live\n".to_vec())
            .unwrap()
            .wait()
            .unwrap();
        assert!(live.body.ends_with(b":1:live"));
        std::fs::write(&gate, b"").unwrap();
        retired.join().unwrap().unwrap();
    });
    let next = pool.try_submit(0, b"new\n".to_vec()).unwrap();
    pool.finish().unwrap();
    assert!(next.wait().unwrap().body.ends_with(b":1:new"));
}

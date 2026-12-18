#![cfg(unix)]

use phpc::pool::{Limits, Pending, Pool, Session};
use std::io::ErrorKind;
use std::process::Command;
use std::time::{Duration, Instant};
use tempfile::TempDir;

// Report the actual worker and its process-local request count. Rejected frames
// or replays reaching the wire will disturb the next response's sequence.
fn worker(index: usize, dir: &TempDir) -> Command {
    let mut cmd = Command::new("php");
    cmd.args([
        "-n",
        "-r",
        r#"
        $n = 0;
        while (($line = fgets(STDIN)) !== false) {
            $name = trim($line);
            if (str_starts_with($name, 'hold') || $name === 'fail') {
                touch("$argv[2]/$name");
                $deadline = microtime(true) + 5;
                while (!file_exists("$argv[2]/release")) {
                    if (microtime(true) >= $deadline) exit(9);
                    usleep(1000);
                }
                if ($name === 'fail') exit(7);
            }
            $body = $argv[1].":".(++$n).":".$name;
            echo "HTTP/1.1 200 OK\r\nContent-Length: ".strlen($body)."\r\n\r\n".$body;
        }
    "#,
    ])
    .arg(index.to_string())
    .arg(dir.path());
    cmd
}

fn pool(dir: &TempDir, workers: usize, queue: usize) -> Pool {
    let limits = Limits {
        workers,
        window: 1,
        queue,
        timeout: Duration::from_secs(5),
    };
    Pool::spawn(limits, |i| worker(i, dir)).unwrap()
}

fn wait_for(dir: &TempDir, name: &str) {
    let marker = dir.path().join(name);
    let deadline = Instant::now() + Duration::from_secs(3);
    while !marker.exists() {
        assert!(Instant::now() < deadline, "worker never reached {name}");
        std::thread::sleep(Duration::from_millis(1));
    }
}

fn release(dir: &TempDir) {
    std::fs::write(dir.path().join("release"), b"").unwrap();
}

fn schedule(pool: &Pool, session: &mut Session, name: &str) -> Pending {
    pool.try_schedule(session, format!("{name}\n").into_bytes())
        .unwrap()
}

fn rejected(pool: &Pool, session: &mut Session, kind: ErrorKind) {
    let result = pool.try_schedule(session, b"rejected\n".to_vec());
    assert_eq!(result.err().unwrap().kind(), kind);
}

fn reply(ticket: Pending, index: usize, sequence: usize, name: &str) {
    assert_eq!(
        ticket.wait().unwrap().body,
        format!("{index}:{sequence}:{name}").as_bytes()
    );
}

#[test]
fn invalid_frames_leave_sessions_unpinned_and_idle_ties_rotate() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 3, 0);
    let mut owners = Vec::new();
    for round in 1..=2 {
        for _ in 0..3 {
            let mut session = Session::default();
            assert_eq!(session.worker(), None);
            for frame in [vec![], vec![b'x'; 16385]] {
                let error = pool.try_schedule(&mut session, frame).err().unwrap();
                assert_eq!(error.kind(), ErrorKind::InvalidInput);
                assert_eq!(session.worker(), None);
            }
            let ticket = schedule(&pool, &mut session, "valid");
            let owner = session.worker().unwrap();
            reply(ticket, owner, round, "valid");
            owners.push(owner);
        }
    }
    assert_eq!(owners[..3], owners[3..]);
    owners[..3].sort_unstable();
    assert_eq!(owners[..3], [0, 1, 2]);
    pool.finish().unwrap();
}

#[test]
fn least_loaded_counts_both_active_and_queued_work_before_saturation() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 2, 2);
    let first = pool.try_submit(0, b"hold-first\n".to_vec()).unwrap();
    wait_for(&dir, "hold-first");

    // Repeatedly return to loads (1, 0) so rotation alone cannot pass.
    for sequence in 1..=2 {
        let mut session = Session::default();
        let ticket = schedule(&pool, &mut session, "light");
        assert_eq!(session.worker(), Some(1));
        reply(ticket, 1, sequence, "light");
    }

    let second = pool.try_submit(1, b"hold-second\n".to_vec()).unwrap();
    wait_for(&dir, "hold-second");
    let queued = pool.try_submit(0, b"queued\n".to_vec()).unwrap();
    // Both workers have one active request and spare capacity. Only the
    // waiting request distinguishes their loads.
    let mut session = Session::default();
    let ticket = schedule(&pool, &mut session, "lighter");
    assert_eq!(session.worker(), Some(1));
    release(&dir);
    pool.finish().unwrap();
    reply(first, 0, 1, "hold-first");
    reply(queued, 0, 2, "queued");
    reply(second, 1, 3, "hold-second");
    reply(ticket, 1, 4, "lighter");
}

#[test]
fn saturation_neither_moves_a_pinned_session_nor_binds_a_new_one() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 2, 1);
    let mut pinned = Session::default();
    let start = schedule(&pool, &mut pinned, "start");
    let owner = pinned.worker().unwrap();
    reply(start, owner, 1, "start");

    let occupied = pool.try_submit(owner, b"hold-owner\n".to_vec()).unwrap();
    wait_for(&dir, "hold-owner");
    let queued = pool.try_submit(owner, b"queued\n".to_vec()).unwrap();
    rejected(&pool, &mut pinned, ErrorKind::WouldBlock);
    assert_eq!(pinned.worker(), Some(owner));

    let mut peer = Session::default();
    let other = schedule(&pool, &mut peer, "hold-peer");
    assert_eq!(peer.worker(), Some(1 - owner));
    wait_for(&dir, "hold-peer");
    let mut last = Session::default();
    let final_slot = schedule(&pool, &mut last, "last");
    assert_eq!(last.worker(), Some(1 - owner));
    let mut fresh = Session::default();
    rejected(&pool, &mut fresh, ErrorKind::WouldBlock);
    assert_eq!(fresh.worker(), None);

    release(&dir);
    reply(occupied, owner, 2, "hold-owner");
    reply(queued, owner, 3, "queued");
    reply(other, 1 - owner, 1, "hold-peer");
    reply(final_slot, 1 - owner, 2, "last");
    reply(schedule(&pool, &mut pinned, "resume"), owner, 4, "resume");
    let retry = schedule(&pool, &mut fresh, "retry");
    let index = fresh.worker().unwrap();
    reply(retry, index, if index == owner { 5 } else { 3 }, "retry");
    pool.finish().unwrap();
}

#[test]
fn overlap_is_blocked_until_wait_even_when_the_response_is_ready() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 1, 2);
    let mut session = Session::default();
    let first = schedule(&pool, &mut session, "hold");
    wait_for(&dir, "hold");
    rejected(&pool, &mut session, ErrorKind::WouldBlock);
    let barrier = pool.try_submit(0, b"barrier\n".to_vec()).unwrap();
    release(&dir);
    // Ordered replies guarantee the first response has reached its ticket.
    reply(barrier, 0, 2, "barrier");
    rejected(&pool, &mut session, ErrorKind::WouldBlock);
    reply(first, 0, 1, "hold");
    reply(schedule(&pool, &mut session, "resume"), 0, 3, "resume");
    pool.finish().unwrap();
}

#[test]
fn abandoning_an_accepted_ticket_permanently_invalidates_only_its_session() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 1, 2);
    let mut abandoned = Session::default();
    let ticket = schedule(&pool, &mut abandoned, "hold");
    wait_for(&dir, "hold");
    drop(ticket);
    rejected(&pool, &mut abandoned, ErrorKind::BrokenPipe);
    let mut unread = Session::default();
    let ready = schedule(&pool, &mut unread, "unread");
    let mut good = Session::default();
    let next = schedule(&pool, &mut good, "next");
    release(&dir);
    reply(next, 0, 3, "next");
    drop(ready);
    rejected(&pool, &mut unread, ErrorKind::BrokenPipe);
    rejected(&pool, &mut abandoned, ErrorKind::BrokenPipe);
    reply(schedule(&pool, &mut good, "again"), 0, 4, "again");
    pool.finish().unwrap();
}

#[test]
fn same_worker_index_in_another_pool_or_generation_cannot_resume_a_session() {
    let dir = tempfile::tempdir().unwrap();
    let original = pool(&dir, 1, 1);
    let other = pool(&dir, 1, 1);
    let mut session = Session::default();
    reply(schedule(&original, &mut session, "first"), 0, 1, "first");
    rejected(&other, &mut session, ErrorKind::BrokenPipe);
    let mut fresh = Session::default();
    reply(schedule(&other, &mut fresh, "other"), 0, 1, "other");
    other.finish().unwrap();

    let mut old = Session::default();
    let accepted = schedule(&original, &mut old, "old");
    original.recycle(0, worker(0, &dir)).unwrap();
    reply(accepted, 0, 2, "old");
    rejected(&original, &mut old, ErrorKind::BrokenPipe);
    let mut replacement = Session::default();
    reply(schedule(&original, &mut replacement, "new"), 0, 1, "new");
    original.finish().unwrap();
}

#[test]
fn failure_never_replays_work_and_new_sessions_use_the_surviving_worker() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 2, 1);
    let mut lost = Session::default();
    let failed = schedule(&pool, &mut lost, "fail");
    let owner = lost.worker().unwrap();
    wait_for(&dir, "fail");
    let queued = pool.try_submit(owner, b"queued\n".to_vec()).unwrap();
    release(&dir);
    assert_eq!(failed.wait().err().unwrap().kind(), ErrorKind::BrokenPipe);
    assert_eq!(queued.wait().err().unwrap().kind(), ErrorKind::BrokenPipe);
    rejected(&pool, &mut lost, ErrorKind::BrokenPipe);

    let mut survivor = Session::default();
    let accepted = schedule(&pool, &mut survivor, "live");
    assert_eq!(survivor.worker(), Some(1 - owner));
    let mut fresh = Session::default();
    let next = schedule(&pool, &mut fresh, "next");
    assert_eq!(fresh.worker(), Some(1 - owner));
    assert!(pool.finish().is_err());
    reply(accepted, 1 - owner, 1, "live");
    reply(next, 1 - owner, 2, "next");
}

#[test]
fn polling_releases_the_session_only_after_receiving_its_reply() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 1, 1);
    let mut session = Session::default();
    let mut first = schedule(&pool, &mut session, "hold-polled");
    wait_for(&dir, "hold-polled");
    assert!(first.try_wait().unwrap().is_none());
    rejected(&pool, &mut session, ErrorKind::WouldBlock);
    let barrier = pool.try_submit(0, b"barrier\n".to_vec()).unwrap();
    release(&dir);
    reply(barrier, 0, 2, "barrier");
    let response = first.try_wait().unwrap().unwrap();
    assert_eq!(response.body, b"0:1:hold-polled");
    assert!(first.submitted().elapsed() >= response.elapsed);
    let next = schedule(&pool, &mut session, "after-poll");
    drop(first);
    rejected(&pool, &mut session, ErrorKind::WouldBlock);
    reply(next, 0, 3, "after-poll");
    pool.finish().unwrap();
}

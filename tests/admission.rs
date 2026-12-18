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

fn schedule_with_deadline(pool: &Pool, session: &mut Session, name: &str) -> Pending {
    pool.try_schedule_until(
        session,
        format!("{name}\n").into_bytes(),
        Instant::now() + Duration::from_secs(5),
    )
    .unwrap()
}

fn rejected(pool: &Pool, session: &mut Session, kind: ErrorKind) {
    let result = pool.try_schedule(session, b"rejected\n".to_vec());
    assert_eq!(result.err().unwrap().kind(), kind);
}

fn rejected_with_deadline(pool: &Pool, session: &mut Session, kind: ErrorKind) {
    let result = pool.try_schedule_until(
        session,
        b"rejected\n".to_vec(),
        Instant::now() + Duration::from_secs(5),
    );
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
    rejected_with_deadline(&pool, &mut pinned, ErrorKind::WouldBlock);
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

#[test]
fn expired_submission_neither_binds_the_session_nor_reaches_php() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 1, 0);
    for (sequence, mut session) in [(1, Session::default()), (2, Session::shared())] {
        let result = pool.try_schedule_until(&mut session, b"expired\n".to_vec(), Instant::now());
        assert_eq!(result.err().unwrap().kind(), ErrorKind::TimedOut);
        assert_eq!(session.worker(), None);
        reply(schedule(&pool, &mut session, "retry"), 0, sequence, "retry");
    }
    pool.finish().unwrap();
}

#[test]
fn queued_expiry_skips_the_wire_and_releases_sessions_only_on_consumption() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 1, 3);
    let hold = pool.try_submit(0, b"hold-window\n".to_vec()).unwrap();
    wait_for(&dir, "hold-window");

    let mut pinned = Session::default();
    let mut shared = Session::shared();
    let deadline = Instant::now() + Duration::from_millis(100);
    let waiting = pool
        .try_schedule_until(&mut pinned, b"expired-wait\n".to_vec(), deadline)
        .unwrap();
    let mut polled = pool
        .try_schedule_until(&mut shared, b"expired-poll\n".to_vec(), deadline)
        .unwrap();
    let barrier = pool.try_submit(0, b"hold-barrier\n".to_vec()).unwrap();
    std::thread::sleep(deadline.saturating_duration_since(Instant::now()));
    release(&dir);
    reply(hold, 0, 1, "hold-window");
    // Bound the wait for the writer to restore its credit and pass both jobs.
    wait_for(&dir, "hold-barrier");
    reply(barrier, 0, 2, "hold-barrier");
    rejected(&pool, &mut pinned, ErrorKind::WouldBlock);
    rejected(&pool, &mut shared, ErrorKind::WouldBlock);
    assert_eq!(waiting.wait().err().unwrap().kind(), ErrorKind::TimedOut);
    assert_eq!(polled.try_wait().err().unwrap().kind(), ErrorKind::TimedOut);

    reply(schedule(&pool, &mut pinned, "retry"), 0, 3, "retry");
    let next = schedule(&pool, &mut shared, "retry-poll");
    drop(polled);
    rejected(&pool, &mut shared, ErrorKind::WouldBlock);
    reply(next, 0, 4, "retry-poll");
    pool.finish().unwrap();
}

#[test]
fn deadline_does_not_cancel_an_in_flight_response() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 1, 1);
    let mut session = Session::default();
    // Start PHP before the timed request. The marker proves it read the frame.
    reply(schedule(&pool, &mut session, "warm"), 0, 1, "warm");
    let deadline = Instant::now() + Duration::from_millis(150);
    let mut ticket = pool
        .try_schedule_until(&mut session, b"hold-sent\n".to_vec(), deadline)
        .unwrap();
    wait_for(&dir, "hold-sent");
    std::thread::sleep(deadline.saturating_duration_since(Instant::now()));
    assert!(ticket.try_wait().unwrap().is_none());
    rejected(&pool, &mut session, ErrorKind::WouldBlock);
    release(&dir);
    reply(ticket, 0, 2, "hold-sent");
    reply(schedule(&pool, &mut session, "after"), 0, 3, "after");
    pool.finish().unwrap();
}

#[test]
fn shared_sessions_reconsider_load_on_each_admission_but_never_overlap() {
    for admit in [schedule, schedule_with_deadline] {
        let dir = tempfile::tempdir().unwrap();
        let pool = pool(&dir, 2, 1);
        let mut session = Session::shared();
        let first = admit(&pool, &mut session, "start");
        let owner = session.worker().unwrap();
        let hold = pool.try_submit(owner, b"hold-owner\n".to_vec()).unwrap();
        wait_for(&dir, "hold-owner");
        // The first reply is ready but unread. A peer is completely idle.
        rejected(&pool, &mut session, ErrorKind::WouldBlock);
        rejected_with_deadline(&pool, &mut session, ErrorKind::WouldBlock);
        assert_eq!(session.worker(), Some(owner));
        reply(first, owner, 1, "start");

        // The original worker has spare queue capacity. Rotation alone or
        // spilling only on saturation would both get this wrong.
        for sequence in 1..=2 {
            let ticket = admit(&pool, &mut session, "light");
            assert_eq!(session.worker(), Some(1 - owner));
            reply(ticket, 1 - owner, sequence, "light");
        }
        release(&dir);
        reply(hold, owner, 2, "hold-owner");
        pool.finish().unwrap();
    }
}

#[test]
fn shared_session_survives_clean_recycle_but_cannot_change_pools() {
    let dir = tempfile::tempdir().unwrap();
    let original = pool(&dir, 1, 1);
    let other = pool(&dir, 1, 1);
    let mut session = Session::shared();
    let first = schedule(&original, &mut session, "original");
    original.recycle(0, worker(0, &dir)).unwrap();
    rejected(&original, &mut session, ErrorKind::WouldBlock);
    reply(first, 0, 1, "original");
    reply(
        schedule_with_deadline(&original, &mut session, "replacement"),
        0,
        1,
        "replacement",
    );
    rejected(&other, &mut session, ErrorKind::BrokenPipe);
    rejected_with_deadline(&other, &mut session, ErrorKind::BrokenPipe);
    original.finish().unwrap();
    other.finish().unwrap();
}

#[test]
fn shared_sessions_cannot_fail_over_after_losing_a_reply() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 2, 1);
    let mut lost = Session::shared();
    let failed = schedule_with_deadline(&pool, &mut lost, "fail");
    let owner = lost.worker().unwrap();
    wait_for(&dir, "fail");
    let queued = pool.try_submit(owner, b"queued\n".to_vec()).unwrap();
    release(&dir);
    assert_eq!(failed.wait().err().unwrap().kind(), ErrorKind::BrokenPipe);
    assert_eq!(queued.wait().err().unwrap().kind(), ErrorKind::BrokenPipe);
    rejected(&pool, &mut lost, ErrorKind::BrokenPipe);
    rejected_with_deadline(&pool, &mut lost, ErrorKind::BrokenPipe);

    let mut abandoned = Session::shared();
    drop(schedule(&pool, &mut abandoned, "abandoned"));
    rejected(&pool, &mut abandoned, ErrorKind::BrokenPipe);
    let mut fresh = Session::shared();
    reply(schedule(&pool, &mut fresh, "live"), 1 - owner, 2, "live");
    rejected(&pool, &mut abandoned, ErrorKind::BrokenPipe);
    assert!(pool.finish().is_err());
}

#[test]
fn expiration_frees_capacity_behind_an_older_job_while_the_socket_is_busy() {
    let dir = tempfile::tempdir().unwrap();
    let pool = pool(&dir, 1, 2);
    let hold = pool.try_submit(0, b"hold-active\n".to_vec()).unwrap();
    wait_for(&dir, "hold-active");
    let older = pool.try_submit(0, b"older\n".to_vec()).unwrap();
    let deadline = Instant::now() + Duration::from_millis(100);
    let expires = pool
        .try_submit_until(0, b"expires\n".to_vec(), deadline)
        .unwrap();
    // The PHP fixture exits on its own if the writer waits for a socket
    // credit instead of waking at the earlier deadline.
    assert_eq!(expires.wait().err().unwrap().kind(), ErrorKind::TimedOut);
    assert!(Instant::now() >= deadline);
    let next = pool.try_submit(0, b"next\n".to_vec()).unwrap();
    release(&dir);
    reply(hold, 0, 1, "hold-active");
    reply(older, 0, 2, "older");
    reply(next, 0, 3, "next");
    pool.finish().unwrap();
}

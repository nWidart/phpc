use std::env;
use std::fs;
use std::path::Path;
use std::process::Command;

fn run(root: &Path, mode: &str, code: i32) -> (String, String) {
    let output = Command::new(root.join("worker"))
        .current_dir(root)
        .env_clear()
        .env("TMPDIR", root)
        .env("PHPC_TRACE", "1")
        .env("PHPC_VM_TRACE", "1")
        .env(mode, "1")
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(code), "{mode}: {output:?}");
    (
        String::from_utf8(output.stdout).unwrap(),
        String::from_utf8(output.stderr).unwrap(),
    )
}

fn check_requests(root: &Path, prefix: &str, registry: &str) {
    let (out, log) = run(root, "NORMAL", 0);
    let replies: Vec<_> = out
        .strip_prefix("ready\n")
        .unwrap()
        .split("status ")
        .skip(1)
        .collect();
    assert_eq!(replies.len(), 9, "{out}\n{log}");
    let headers = "header X-Powered-By=PHP/8.4.29\n";
    let content = "header Content-type=text/html; charset=UTF-8\n";
    let done = "chunk shutdown\ncomplete 0\n";
    assert_eq!(
        replies[0],
        format!(
            "201\n{headers}header X-List=first\nheader X-List=second\n\
        header Set-Cookie=one=a\nheader Set-Cookie=two=b\n{content}chunk 42 {registry},phpc,Zend OPcache\n{done}"
        ),
        "{log}"
    );
    let ok = format!("200\n{headers}{content}");
    assert_eq!(
        replies[1],
        format!("{ok}chunk add(): Return value must be of type int, float returned\n{done}")
    );
    assert_eq!(
        replies[2],
        format!("500\n{headers}{content}chunk shutdown\ncomplete 255\n")
    );
    assert_eq!(replies[3], format!("{ok}chunk shutdown\ncomplete 23\n"));
    assert_eq!(replies[4], format!("{ok}chunk 3\n{done}"));
    let upload = replies[5]
        .strip_prefix(&format!("{ok}chunk "))
        .unwrap()
        .strip_suffix(&format!("\n{done}"))
        .unwrap();
    assert_eq!(Path::new(upload).parent(), Some(root));
    assert!(!Path::new(upload).exists(), "upload survived shutdown");
    assert_eq!(replies[6], format!("{ok}chunk a\0b\n{done}"));
    assert_eq!(replies[7], format!("{ok}complete 0\n"));
    assert_eq!(replies[8], replies[4]);
    assert_eq!(
        log.matches("Uncaught RuntimeException: worker test exception")
            .count(),
        1,
        "{log}"
    );
    assert_eq!(log.matches("Fatal error").count(), 1, "{log}");
    let modules = format!("phpc_vm {prefix}index.php\nphpc_vm {prefix}helper.php\n");
    assert_eq!(log.matches(&modules).count(), 9, "{log}");
    let calls = log
        .lines()
        .filter(|line| line.starts_with("phpc_native"))
        .collect::<Vec<_>>();
    assert_eq!(
        calls,
        [
            "phpc_native_0 native",
            "phpc_native_0 fallback",
            "phpc_native_0 native",
            "phpc_native_0 native"
        ]
    );
}

fn check_failures(root: &Path) {
    let (out, log) = run(root, "BAD_PROFILE", 1);
    assert!(
        out.is_empty() && log.contains("Zend system ID mismatch"),
        "{out}\n{log}"
    );
    let (out, log) = run(root, "FAIL_START", 1);
    assert_eq!(out, "ready\n");
    assert_eq!(log, "phpc: web request startup failed\n");
    for mode in ["LOSE_HOOK", "FAIL_WRITE"] {
        let (out, log) = run(root, mode, 1);
        assert!(
            out.starts_with("ready\nstatus 201\n") && !out.contains("complete"),
            "{out}"
        );
        assert_eq!(out.matches("status ").count(), 1);
        if mode == "LOSE_HOOK" {
            assert!(log.contains("could not restore web worker state"), "{log}");
        }
    }

    // Damage an unrequested raw module. A check deferred to the first include
    // would allow this worker to announce readiness and serve every request.
    let exe = root.join("worker");
    let mut bytes = fs::read(&exe).unwrap();
    let marker = b"unrequested-web-module";
    let offset = bytes
        .windows(marker.len())
        .position(|w| w == marker)
        .unwrap();
    bytes[offset] ^= 1;
    fs::write(&exe, bytes).unwrap();
    #[cfg(target_os = "macos")]
    assert!(
        Command::new("codesign")
            .args(["--force", "-s", "-"])
            .arg(&exe)
            .status()
            .unwrap()
            .success()
    );
    let (out, log) = run(root, "NORMAL", 1);
    assert!(
        out.is_empty() && log.contains("invalid embedded VM images"),
        "{out}\n{log}"
    );
}

#[test]
fn web_worker() {
    let Some(runtime) = env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping web worker test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    // Avoid toolchain() re-execing the entire test runner when PATH differs.
    // The one-line fixture helper needs PHPC_COST_MODEL=0 to get a native
    // entry, and the build reads it in this process.
    let bin = Path::new(&runtime).canonicalize().unwrap().join("bin");
    let path = env::var_os("PATH").unwrap_or_default();
    if env::split_paths(&path).next().as_ref() != Some(&bin)
        || env::var_os("PHPC_COST_MODEL").as_deref() != Some("0".as_ref())
    {
        let path = env::join_paths(std::iter::once(bin).chain(env::split_paths(&path))).unwrap();
        let status = Command::new(env::current_exe().unwrap())
            .args(["--exact", std::thread::current().name().unwrap()])
            .env("PATH", path)
            .env("PHPC_COST_MODEL", "0")
            .status()
            .unwrap();
        assert!(status.success());
        return;
    }
    let fixture = Path::new("tests/fixtures/web");
    for selected in [false, true] {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let app = root.join("app");
        let prefix = if selected { "public/" } else { "" };
        let public = app.join(prefix);
        fs::create_dir_all(&public).unwrap();
        let entry = public.join("index.php");
        fs::copy(fixture.join("index.php"), &entry).unwrap();
        fs::write(public.join("helper.php"), "<?php function helper() {}").unwrap();
        let mut args = Vec::new();
        let registry = if selected {
            fs::write(app.join("composer.json"), r#"{"name":"example/web"}"#).unwrap();
            let dump = Command::new("composer")
                .args(["dump-autoload", "--no-scripts", "--no-plugins", "--no-dev"])
                .env("COMPOSER_DISABLE_NETWORK", "1")
                .env("COMPOSER_HOME", root.join("home"))
                .env_remove("COMPOSER")
                .env_remove("COMPOSER_VENDOR_DIR")
                .current_dir(&app)
                .output()
                .unwrap();
            assert!(dump.status.success(), "{dump:?}");
            args.push("--auto-extensions".into());
            "Core,date,pcre,filter,hash,json,standard,SPL,random,Reflection".to_owned()
        } else {
            let trace = root.join("trace");
            fs::write(&trace, "phpc_vm unused.php\n").unwrap();
            fs::write(
                public.join("unused.php"),
                "<?php echo 'unrequested-web-module';",
            )
            .unwrap();
            args.push(format!("--raw-modules={}", trace.display()).into());
            let php = Command::new("php")
                .args(["-n", "-r", "echo implode(',', get_loaded_extensions());"])
                .output()
                .unwrap();
            assert!(php.status.success());
            String::from_utf8(php.stdout).unwrap()
        };
        args.extend(["-d".into(), "precision=5".into()]);
        if selected {
            args.push("--composer".into());
        }
        args.extend([entry.into(), root.join("worker").into()]);
        if !selected {
            args.extend(["helper.php".into(), "unused.php".into()]);
        }
        super::super::build_for(&args, Some(super::Host::Harness(fixture.join("host.c")))).unwrap();
        fs::remove_dir_all(&app).unwrap();
        check_requests(&root, prefix, &registry);
        if !selected {
            check_failures(&root);
        }
    }
}

// No SDK needed. A matching file digest alone does not prove that the image
// came from the selected producer, even when it is stored compressed.
#[test]
fn web_images_require_the_producer_id() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let system_id = "a".repeat(32);
    let cache = root.join(&system_id).join("__phpc__");
    fs::create_dir_all(&cache).unwrap();
    for (id, valid) in [("b".repeat(32), false), (system_id.clone(), true)] {
        let bytes = format!("OPCACHE\0{id}{}", "x".repeat(512));
        fs::write(cache.join("index.php.bin"), &bytes).unwrap();
        let app = crate::vm::Compiled {
            system_id: system_id.clone(),
            entry: "index.php".into(),
            modules: [("index.php".into(), crate::digest(bytes.as_bytes()))].into(),
        };
        let result = super::super::images(
            root,
            &app,
            &[],
            &super::super::Storage::Compressed,
            Some(&super::Assets::default()),
        );
        assert_eq!(result.is_ok(), valid, "{result:?}");
        assert_eq!(root.join("integrity.h").exists(), valid);
    }
}

#[test]
fn budget_relinks_reuse_the_original_resources_and_rebuild_integrity() {
    use super::super::{Storage, budget, images};
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path();
    let site = root.join("public");
    fs::create_dir_all(site.join("build")).unwrap();
    fs::write(site.join("build/manifest.json"), b"{}").unwrap();
    fs::write(site.join("style.css"), vec![b'x'; 70000]).unwrap();
    let id = "a".repeat(32);
    let bytes = format!("OPCACHE\0{id}{}", "x".repeat(512));
    let cache = root.join(&id).join("__phpc__");
    fs::create_dir_all(&cache).unwrap();
    fs::write(cache.join("index.php.bin"), &bytes).unwrap();
    let app = crate::vm::Compiled {
        system_id: id,
        entry: "index.php".into(),
        modules: [("index.php".into(), crate::digest(bytes.as_bytes()))].into(),
    };
    let mut resources = Vec::new();
    let assets =
        super::Assets::discover(&site.join("index.php"), root, &app, &mut resources).unwrap();
    assert_eq!(resources, ["build/manifest.json"]);
    let snapshot =
        || ["images.bin", "images.h", "integrity.h"].map(|file| fs::read(root.join(file)).unwrap());
    images(root, &app, &resources, &Storage::Raw, Some(&assets)).unwrap();
    let raw = snapshot();
    assert!(raw[0].len() > 70000);
    let layout = images(root, &app, &resources, &Storage::Compressed, Some(&assets)).unwrap();
    let packed = snapshot();
    assert_ne!(raw[2], packed[2]);
    fs::rename(root.join("images.bin"), root.join("packed.bin")).unwrap();
    fs::remove_dir_all(site).unwrap();
    fs::remove_dir_all(root.join("app")).unwrap();
    budget::repack(root, &app, true, &layout, &["index.php"].into()).unwrap();
    assert_eq!(snapshot(), raw);
    budget::repack(root, &app, true, &layout, &Default::default()).unwrap();
    assert_eq!(snapshot(), packed);
}

// Build the same application with a fresh entry and a persistent entry, then
// drive one request sequence through both. Responses must match byte for byte.
fn worker_run(root: &Path, entry: &str) -> (String, String) {
    let fixture = Path::new("tests/fixtures/web/worker");
    let out = root.join(entry);
    let app = out.join("app");
    fs::create_dir_all(&app).unwrap();
    for file in ["app.php", entry] {
        fs::copy(fixture.join(file), app.join(file)).unwrap();
    }
    let args: Vec<std::ffi::OsString> = vec![
        "-d".into(),
        "precision=5".into(),
        app.join(entry).into(),
        out.join("worker").into(),
        "app.php".into(),
    ];
    super::super::build_for(&args, Some(super::Host::Harness(fixture.join("host.c")))).unwrap();
    fs::remove_dir_all(&app).unwrap();
    let output = Command::new(out.join("worker"))
        .current_dir(&out)
        .env_clear()
        .env("TMPDIR", &out)
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(0), "{entry}: {output:?}");
    (
        String::from_utf8(output.stdout).unwrap(),
        String::from_utf8(output.stderr).unwrap(),
    )
}

// Returns false when the caller should return: the SDK is missing, or the
// test already ran again in a child with the SDK tools first on PATH.
fn on_runtime_path() -> bool {
    let Some(runtime) = env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping persistent worker test: PHPC_EMBED_RUNTIME is unset");
        return false;
    };
    let bin = Path::new(&runtime).canonicalize().unwrap().join("bin");
    let path = env::var_os("PATH").unwrap_or_default();
    if env::split_paths(&path).next().as_ref() == Some(&bin) {
        return true;
    }
    let path = env::join_paths(std::iter::once(bin).chain(env::split_paths(&path))).unwrap();
    let status = Command::new(env::current_exe().unwrap())
        .args(["--exact", std::thread::current().name().unwrap()])
        .env("PATH", path)
        .status()
        .unwrap();
    assert!(status.success());
    false
}

#[test]
fn web_persistent_worker_matches_fresh_requests() {
    if !on_runtime_path() {
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let (fresh, fresh_log) = worker_run(&root, "index.php");
    let (worker, worker_log) = worker_run(&root, "worker.php");
    let split = |out: &str| -> Vec<String> {
        out.strip_prefix("ready\n")
            .unwrap()
            .split("request ")
            .skip(1)
            .map(str::to_owned)
            .collect()
    };
    let (fresh, worker) = (split(&fresh), split(&worker));
    assert_eq!(fresh.len(), 84, "{fresh:?}\n{fresh_log}");
    assert_eq!(worker.len(), fresh.len(), "{worker:?}\n{worker_log}");
    // Static properties persist within one lifecycle and upload names are
    // random. Every other response, including status codes, headers, exits
    // and errors, must match.
    assert_eq!(
        fresh[20],
        "/static\nstatus 200\nheader X-Powered-By=PHP/8.4.29\nheader Content-type=text/html; charset=UTF-8\nchunk static 1\ncomplete 0\n"
    );
    assert_eq!(worker[20], fresh[20].replace("static 1", "static 2"));
    for (i, (a, b)) in fresh.iter().zip(&worker).enumerate() {
        if i != 5 && i != 20 {
            assert_eq!(a, b, "request {i}\n{worker_log}");
        }
    }
    let expect = |i: usize, text: &str| assert!(fresh[i].contains(text), "{i}: {}", fresh[i]);
    expect(
        1,
        "status 201\nheader X-List=first\nheader X-List=second\nheader Set-Cookie=one=a\n",
    );
    expect(
        2,
        r#""status":200,"headers":["X-Powered-By: PHP\/8.4.29"],"sent":false,"level":0"#,
    );
    expect(3, "chunk outer INNER\ncomplete 0");
    expect(10, "chunk session 2");
    expect(11, r#""session":[1,"",false]"#);
    expect(13, r#""precision":"5""#);
    expect(13, r#""cwd":true"#);
    expect(15, r#""error":null"#);
    expect(16, "chunk early\nchunk  late\ncomplete 0");
    expect(17, r#""files":[]"#);
    expect(21, "chunk bye\ncomplete 7");
    expect(23, "status 500\n");
    expect(23, "complete 255");
    expect(25, "chunk before\ncomplete 255");
    expect(28, r#""globals":false"#);
    expect(29, "chunk /a\n");
    expect(32, "chunk /b\n");
    for (reply, entry) in [(&fresh[5], "index.php"), (&worker[5], "worker.php")] {
        let upload = reply
            .lines()
            .find_map(|l| l.strip_prefix("chunk "))
            .unwrap();
        assert_eq!(Path::new(upload).parent(), Some(root.join(entry).as_path()));
        assert!(!Path::new(upload).exists(), "upload survived the request");
    }
    // One boot per fresh request. The worker boots again only after changed
    // settings, exit, an uncaught exception, a fatal error, a changed global
    // variable and a listed setting changed to a second value. Its first value
    // and a repeat of it keep the lifecycle.
    assert_eq!(fresh_log.matches("boot fresh").count(), 84, "{fresh_log}");
    assert_eq!(worker_log.matches("boot worker").count(), 7, "{worker_log}");
    for log in [&fresh_log, &worker_log] {
        assert_eq!(
            log.matches("Uncaught RuntimeException: worker fixture exception")
                .count(),
            1,
            "{log}"
        );
        assert_eq!(
            log.matches("Fatal error:  Allowed memory size").count(),
            1,
            "{log}"
        );
    }
}

// One lifecycle serves thousands of requests with a query string, cookies and
// headers. Request data must not accumulate on the request heap.
#[test]
fn web_persistent_worker_keeps_memory_flat() {
    if !on_runtime_path() {
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let fixture = Path::new("tests/fixtures/web/memory");
    let app = root.join("app");
    fs::create_dir_all(&app).unwrap();
    fs::copy(fixture.join("worker.php"), app.join("worker.php")).unwrap();
    let args: Vec<std::ffi::OsString> =
        vec![app.join("worker.php").into(), root.join("worker").into()];
    super::super::build_for(&args, Some(super::Host::Harness(fixture.join("host.c")))).unwrap();
    fs::remove_dir_all(&app).unwrap();
    let output = Command::new(root.join("worker"))
        .current_dir(&root)
        .env_clear()
        .env("TMPDIR", &root)
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    let stdout = String::from_utf8(output.stdout).unwrap();
    let usage: Vec<i64> = stdout
        .lines()
        .enumerate()
        .map(|(i, line)| {
            // filter_input() and $_GET must both see this request's input.
            let fields: Vec<_> = line.split(' ').collect();
            assert_eq!(fields[1..], [i.to_string(), i.to_string()], "{line}");
            fields[0].parse().unwrap()
        })
        .collect();
    assert_eq!(usage.len(), 3000);
    // Allow one-time growth from caches that warm up in early requests.
    let growth = usage[2999] - usage[99];
    assert!(growth < 4096, "grew {growth} bytes: {:?}", &usage[..10]);
}

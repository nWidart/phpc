#![cfg(all(unix, any(target_arch = "aarch64", target_arch = "x86_64")))]

use sha2::{Digest, Sha256};
use std::fs;
use std::os::unix::fs::{PermissionsExt, symlink};
use std::path::Path;
use std::process::{Command, Output};

const SOURCE: &[u8] = b"<?php echo __FILE__;\n";
const PINS: &str = include_str!("../src/docker/v0.1.0.txt");

fn run(dir: &Path, args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(dir)
        .env("PATH", dir)
        .env("PHPC_EMBED_RUNTIME", "unusable")
        .arg("compile")
        .arg("--docker")
        .args(args)
        .output()
        .unwrap()
}

fn docker(dir: &Path, script: &str) {
    let path = dir.join("docker");
    fs::write(&path, format!("#!/bin/sh\nset -eu\n{script}\n")).unwrap();
    fs::set_permissions(path, fs::Permissions::from_mode(0o755)).unwrap();
}

fn fixture() -> Vec<u8> {
    let mut elf = vec![0; 64];
    elf[..6].copy_from_slice(b"\x7fELF\x02\x01");
    elf[16] = 3;
    elf[18] = if cfg!(target_arch = "aarch64") {
        183
    } else {
        62
    };
    elf
}

fn transfer(elf: &[u8]) -> Vec<u8> {
    let mut bytes = elf.to_vec();
    bytes.extend(format!("{:x}  -\n", Sha256::digest(elf)).bytes());
    bytes
}

#[test]
fn only_the_script_and_its_basename_reach_the_pinned_builder() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::create_dir(dir.join("private app")).unwrap();
    fs::write(dir.join("private app/main.php"), SOURCE).unwrap();
    fs::write(dir.join("reply"), transfer(&fixture())).unwrap();
    docker(
        dir,
        r#"printf '%s\n' "$@" > args
/bin/cat > input
/bin/cat reply"#,
    );
    for offline in [true, false] {
        let mut args = vec!["private app/main.php", "-o", "my command"];
        if offline {
            args.insert(0, "--offline");
        }
        let output = run(dir, &args);
        assert!(output.status.success(), "{output:?}");
        assert_eq!(fs::read(dir.join("input")).unwrap(), SOURCE);
        let args = fs::read_to_string(dir.join("args")).unwrap();
        let image = PINS
            .lines()
            .find_map(|s| s.strip_prefix("builder="))
            .unwrap();
        for arg in [
            "run",
            "--rm",
            "--interactive",
            "--network=none",
            "--read-only",
            "--user=10001:10001",
            "--cap-drop=ALL",
            "main.php",
            image,
            if offline {
                "--pull=never"
            } else {
                "--pull=missing"
            },
        ] {
            assert!(args.lines().any(|a| a == arg), "{args}");
        }
        for hidden in ["private app", "my command", "--mount", "--volume", "-v\n"] {
            assert!(!args.contains(hidden), "{args}");
        }
        let file = dir.join("my command");
        assert_eq!(fs::read(&file).unwrap(), fixture());
        assert_eq!(file.metadata().unwrap().permissions().mode() & 0o777, 0o700);
        fs::remove_file(file).unwrap();
    }
}

#[test]
fn errors_before_the_build_leave_files_and_docker_alone() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(dir.join("main.php"), SOURCE).unwrap();
    let args = ["main.php", "-o", "out"];
    let result = run(dir, &args);
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("cannot run docker"));
    docker(dir, ": > called");
    symlink("missing", dir.join("out")).unwrap();
    for args in [
        &args[..],
        &["main.php", "-o", "main.php"],
        &["missing.php", "-o", "target"],
        &["--offline", "main.php"],
        &["main.php", "--out", "target"],
    ] {
        assert!(!run(dir, args).status.success());
    }
    assert!(dir.join("out").is_symlink());
    assert_eq!(fs::read(dir.join("main.php")).unwrap(), SOURCE);
    assert!(!dir.join("called").exists());
}

#[test]
fn failed_truncated_and_wrong_target_builds_never_publish() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(dir.join("main.php"), SOURCE).unwrap();
    let args = ["--offline", "main.php", "-o", "out"];
    docker(dir, "/bin/cat reply");
    let mut wrong = fixture();
    wrong[18] ^= 1;
    let mut damaged = transfer(&fixture());
    damaged[60] ^= 1;
    for bytes in [
        vec![],
        fixture(),
        damaged,
        transfer(&wrong),
        transfer(&[0; 64]),
    ] {
        fs::write(dir.join("reply"), bytes).unwrap();
        let result = run(dir, &args);
        assert!(!result.status.success());
        assert!(String::from_utf8_lossy(&result.stderr).contains("invalid or incomplete"));
        assert!(!dir.join("out").exists());
    }
    fs::write(dir.join("reply"), transfer(&fixture())).unwrap();
    docker(dir, "/bin/cat reply; exit 125");
    let result = run(dir, &args);
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("without --offline"));
    assert_eq!(fs::read_dir(dir).unwrap().count(), 3);
    docker(dir, "echo keep > out; /bin/cat reply");
    assert!(!run(dir, &args).status.success());
    assert_eq!(fs::read(dir.join("out")).unwrap(), b"keep\n");
    assert_eq!(fs::read_dir(dir).unwrap().count(), 4);
}

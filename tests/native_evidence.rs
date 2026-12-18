//! Stock output alone cannot distinguish native execution from a Zend-only build.
use std::fs;
use std::path::Path;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

#[derive(Clone, Copy, Debug)]
enum Build {
    Packed,
    PackedCost,
    Embedded,
    EmbeddedProfile,
}

impl Build {
    fn embedded(self) -> bool {
        matches!(self, Self::Embedded | Self::EmbeddedProfile)
    }

    fn trace(self, case: &str) -> String {
        // IDs compact as the cost rule drops tiny and the profile drops cold.
        let fee = match self {
            Self::Packed | Self::Embedded => 4,
            Self::PackedCost => 3,
            Self::EmbeddedProfile => 2,
        };
        match case {
            "property" => concat!(
                "phpc_native_0 native\nphpc_native_0 native\n", // read, then mutate
                "phpc_native_0 fallback\n",                     // subclass override
                "phpc_native_0 fallback\n",                     // unset property
                "phpc_native_0 fallback\n",                     // overflow
                "phpc_native_0 native\n",                       // recovery
            )
            .into(),
            // The first call precedes require. Overflow later replays both
            // payable and the linked target, even if training never loaded it.
            "linked" => format!(
                "phpc_native_1 fallback\nphpc_native_1 native\n\
                 phpc_native_1 fallback\nphpc_native_{fee} fallback\nphpc_native_1 native\n"
            ),
            "cold" => match self {
                Self::Packed | Self::Embedded => {
                    "phpc_native_2 native\nphpc_native_3 native\nphpc_native_3 fallback\n".into()
                }
                Self::PackedCost => "phpc_native_2 native\nphpc_native_2 fallback\n".into(),
                Self::EmbeddedProfile => String::new(),
            },
            _ => unreachable!(),
        }
    }
}

fn compiler(src: &Path) -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.current_dir(src)
        .env_remove("PHPC_TRACE")
        .env_remove("PHPC_VM_TRACE")
        .env_remove("PHPC_COST_MODEL");
    cmd
}

fn success(cmd: &mut Command) {
    let output = cmd.output().unwrap();
    assert!(output.status.success(), "{cmd:?}: {output:?}");
}

fn check(build: Build) {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let src = dir.join("src");
    let moved = dir.join("elsewhere/renamed");
    fs::create_dir(&src).unwrap();
    fs::create_dir(dir.join("elsewhere")).unwrap();
    fs::write(
        src.join("main.php"),
        include_bytes!("fixtures/native/main.php"),
    )
    .unwrap();
    fs::write(
        src.join("pricing.php"),
        include_bytes!("fixtures/native/pricing.php"),
    )
    .unwrap();

    let php = if build.embedded() {
        let Some(sdk) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
            eprintln!("SKIP {build:?}: PHPC_EMBED_RUNTIME is unset");
            return;
        };
        Path::new(&sdk).canonicalize().unwrap().join("bin/php")
    } else {
        "php".into()
    };
    let cases = ["property", "linked", "cold"].map(|case| {
        let stock = Command::new(&php)
            .current_dir(dir)
            .args(["-n", "src/main.php", case])
            .output()
            .unwrap();
        assert_eq!(
            stock.status.code(),
            Some(if case == "cold" { 23 } else { 0 }),
            "{stock:?}"
        );
        assert_eq!(stock.stderr, b"done\n");
        (case, stock)
    });

    let mut build_cmd = compiler(&src);
    let args: &[&str] = match build {
        Build::Packed => &["pack"],
        Build::PackedCost => {
            build_cmd.env("PHPC_COST_MODEL", "1");
            &["pack"]
        }
        Build::Embedded => &["standalone", "--embedded"],
        Build::EmbeddedProfile => {
            let profile = [
                "profile",
                "--embedded",
                "main.php",
                "calls.json",
                "pricing.php",
            ];
            success(
                compiler(&src)
                    .env("PHPC_COST_MODEL", "1")
                    .args(profile)
                    .args(["--", "train"]),
            );
            build_cmd.env("PHPC_COST_MODEL", "1");
            &["standalone", "--embedded", "--profile", "calls.json"]
        }
    };
    success(
        build_cmd
            .args(args)
            .args(["main.php", "out", "pricing.php"]),
    );
    fs::rename(src.join("out"), &moved).unwrap();
    fs::remove_dir_all(&src).unwrap();

    for (case, stock) in cases {
        let mut cmd = if build.embedded() {
            let mut cmd = Command::new(&moved);
            cmd.env_clear();
            cmd
        } else {
            let mut cmd = Command::new(PHPC);
            cmd.arg("exec").arg(&moved).env_remove("PHPC_VM_TRACE");
            cmd
        };
        cmd.current_dir(dir).arg(case).env_remove("PHPC_TRACE");
        let plain = cmd.output().unwrap();
        assert_eq!(plain, stock, "{build:?} {case} without tracing");

        let traced = cmd.env("PHPC_TRACE", "1").output().unwrap();
        let trace = build.trace(case);
        assert_eq!(traced.status, stock.status, "{build:?} {case}");
        assert_eq!(traced.stdout, stock.stdout, "{build:?} {case}");
        let events = traced
            .stderr
            .strip_suffix(stock.stderr.as_slice())
            .expect("missing application stderr");
        let events = std::str::from_utf8(events).unwrap();
        assert_eq!(events, trace, "{build:?} {case} dispatch");
        eprintln!(
            "{build:?} {case} native={} fallback={}",
            events.matches(" native\n").count(),
            events.matches(" fallback\n").count()
        );
    }
}

#[test]
fn moved_pack() {
    check(Build::Packed);
}

#[test]
fn moved_pack_with_cost_selection() {
    check(Build::PackedCost);
}

#[test]
fn moved_embedded() {
    check(Build::Embedded);
}

#[test]
fn moved_embedded_with_cost_and_profile_selection() {
    check(Build::EmbeddedProfile);
}

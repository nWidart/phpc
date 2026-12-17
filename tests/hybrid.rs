use std::fs;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn compare(source: &str, expected_trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("input.php");
    fs::write(&script, source).unwrap();
    let baseline = Command::new("php").arg("-n").arg(&script).output().unwrap();
    assert!(baseline.status.success(), "{baseline:?}");
    let result = Command::new(PHPC)
        .env("PHPC_TRACE", "1")
        .arg("run")
        .arg(script)
        .output()
        .unwrap();
    assert_eq!(result.status, baseline.status, "{result:?}");
    assert_eq!(result.stdout, baseline.stdout);
    assert_eq!(String::from_utf8(result.stderr).unwrap(), expected_trace);
}

#[test]
fn dynamic_dispatch_and_overflow() {
    compare(
        include_str!("../examples/demo.php"),
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn operand_order_named_arguments_and_limits() {
    compare(
        r#"<?php
declare(strict_types=1);
// Byte positions should survive UTF-8 comments like naïve.
function reverse(int $x, int $y): int { return $y - $x; }
function square(int $x, int $unused): int { return $x * $x; }
var_dump(reverse(y: 15, x: 8), square(-8, 3));
foreach ([['reverse', 1, PHP_INT_MIN], ['square', PHP_INT_MAX, 0]] as [$f, $x, $y]) {
    try { var_dump($f($x, $y)); } catch (TypeError $e) { echo $e->getMessage(); }
}
"#,
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_0 fallback\nphpc_native_1 fallback\n",
    );
}

#[test]
fn unsupported_functions_and_non_strict_files_stay_in_zend() {
    for source in [
        "<?php function f(int $a, int $b): int {return $a+$b;} echo f('2', 4);",
        "<?php declare(strict_types=1); function f(int $a,int $b): int { return $a / $b; } echo f(8,2);",
        "<?php declare(strict_types=1); function PHPC_NATIVE_0(int $a,int $b): int {return $a+$b;} echo phpc_native_0(4,5);",
        "<?php declare(strict_types=1); class C { function f(int $a,int $b): int {return $a+$b;} } echo (new C)->f(6,7);",
    ] {
        compare(source, "");
    }
}

#[test]
fn reusable_build_and_no_overwrite() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("input.php");
    let out = dir.path().join("build");
    fs::write(&script, include_str!("../examples/demo.php")).unwrap();
    let mut build = Command::new(PHPC);
    build.arg("build").arg(&script).arg(&out);
    let result = build.output().unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(!build.output().unwrap().status.success());
    fs::remove_file(script).unwrap();
    for (fn_name, answer) in [("multiply", "42"), ("add", "13")] {
        let run = Command::new("php")
            .current_dir(&out)
            .args([
                "-n",
                "-d",
                &format!("extension={}", out.join("native.so").display()),
                "main.php",
                fn_name,
            ])
            .env("PHPC_TRACE", "1")
            .output()
            .unwrap();
        assert!(run.status.success(), "{run:?}");
        assert!(
            String::from_utf8(run.stdout)
                .unwrap()
                .contains(&format!("Dynamic call: {answer}\n"))
        );
        assert!(String::from_utf8(run.stderr).unwrap().contains(" native\n"));
    }
}

#[test]
fn syntax_error_rejected_before_output() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("broken.php");
    fs::write(&script, "<?php function {").unwrap();
    let out = dir.path().join("out");
    let result = Command::new(PHPC)
        .arg("build")
        .arg(&script)
        .arg(&out)
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(!out.exists());
}

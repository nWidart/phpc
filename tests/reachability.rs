use serde_json::Value;
use std::{fs, process::Command};

#[test]
fn discovery_traces_vendor_without_pruning_dynamic_files() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().join("project");
    fs::create_dir_all(root.join("lib")).unwrap();
    fs::write(root.join("composer.json"), r#"{
        "repositories":[{"type":"path","url":"lib","options":{"symlink":false}},{"packagist.org":false}],
        "require":{"demo/lib":"1.0.0"}
    }"#).unwrap();
    fs::write(
        root.join("lib/composer.json"),
        r#"{
        "name":"demo/lib","version":"1.0.0",
        "autoload":{"psr-4":{"Demo\\":"./"},"files":["boot.php"],"classmap":["legacy.php"]}
    }"#,
    )
    .unwrap();
    for (name, code) in [
        ("boot.php", "echo 'boot ';"),
        ("legacy.php", r"namespace Demo; class Base {}"),
        (
            "Known.php",
            r"namespace Demo; require_once __DIR__.'/cycle.php'; class Known extends Base {}",
        ),
        ("cycle.php", "require_once __DIR__.'/Known.php';"),
        ("Late.php", r"namespace Demo; class Late {}"),
        ("late-load.php", "echo 'dynamic ';"),
    ] {
        fs::write(root.join("lib").join(name), format!("<?php {code}")).unwrap();
    }
    fs::write(
        root.join("main.php"),
        r#"<?php
declare(strict_types=1);
use Demo\Known as Example;
require __DIR__.'/vendor/autoload.php';
new Example();
require __DIR__.'/vendor/demo/lib/'.$argv[1];
$name = $argv[2];
$fn = 'get_class';
echo $fn(new $name());
"#,
    )
    .unwrap();
    let install = Command::new("composer")
        .current_dir(&root)
        .env("COMPOSER_HOME", dir.path().join("home"))
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .args([
            "install",
            "--no-interaction",
            "--no-plugins",
            "--no-scripts",
            "--no-dev",
        ])
        .output();
    if matches!(&install, Err(e) if e.kind() == std::io::ErrorKind::NotFound) {
        eprintln!("Skipping reachability test without Composer 2");
        return;
    }
    let install = install.unwrap();
    assert!(install.status.success(), "{install:?}");
    let phpc = |args: &[&str]| {
        let output = Command::new(env!("CARGO_BIN_EXE_phpc"))
            .current_dir(dir.path())
            .args(args)
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        output.stdout
    };
    let plain: Value = serde_json::from_slice(&phpc(&["discover", "project/main.php"])).unwrap();
    let mut report: Value =
        serde_json::from_slice(&phpc(&["discover", "--reachability", "project/main.php"])).unwrap();
    let trace = report
        .as_object_mut()
        .unwrap()
        .remove("reachability")
        .unwrap();
    assert_eq!(report, plain);
    let mut partition = trace["reached"].as_array().unwrap().clone();
    partition.extend_from_slice(trace["bundled_only"].as_array().unwrap());
    partition.sort_by_key(|file| file.as_str().unwrap().to_owned());
    assert_eq!(partition, *plain["files"].as_array().unwrap());
    assert!(
        trace["edges"]
            .as_array()
            .unwrap()
            .iter()
            .any(|edge| edge["at"] == "vendor/demo/lib/Known.php:1"
                && edge["target"] == "vendor/demo/lib/legacy.php"
                && edge["kind"] == "class")
    );
    for name in [
        "main.php",
        "vendor/autoload.php",
        "vendor/demo/lib/boot.php",
        "vendor/demo/lib/Known.php",
        "vendor/demo/lib/cycle.php",
        "vendor/demo/lib/legacy.php",
    ] {
        assert!(
            trace["reached"]
                .as_array()
                .unwrap()
                .iter()
                .any(|v| v == name),
            "{trace}"
        );
    }
    for name in ["vendor/demo/lib/Late.php", "vendor/demo/lib/late-load.php"] {
        assert!(
            trace["bundled_only"]
                .as_array()
                .unwrap()
                .iter()
                .any(|v| v == name),
            "{trace}"
        );
    }
    for (at, kind) in [
        ("main.php:6", "dynamic-include"),
        ("main.php:9", "dynamic-class"),
        ("main.php:9", "dynamic-call"),
    ] {
        assert!(
            trace["unresolved"]
                .as_array()
                .unwrap()
                .iter()
                .any(|v| v["at"] == at && v["kind"] == kind),
            "{trace}"
        );
    }
    let run = |args: &[&str]| {
        Command::new("php")
            .current_dir(dir.path())
            .arg("-n")
            .args(args)
            .args(["late-load.php", r"Demo\Late"])
            .output()
            .unwrap()
    };
    let stock = run(&["project/main.php"]);
    assert_eq!(stock.stdout, br"boot dynamic Demo\Late", "{stock:?}");
    phpc(&["build", "--composer", "project/main.php", "built"]);
    fs::remove_dir_all(&root).unwrap();
    let hybrid = run(&["-d", "extension=built/native.so", "built/app/main.php"]);
    assert_eq!(hybrid, stock);
}

#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::fs;
use std::io::Write;
use std::path::Path;
use std::process::{Command, Stdio};

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

const MAIN: &str = r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int { return $x + $y; }
register_shutdown_function(function () { echo "shutdown\n"; });
echo getmypid(), " ", php_sapi_name(), " ", getcwd(), "\n";
echo $argc, " ", implode("|", $argv), "\n";
if ($_SERVER['argv'] !== $argv || $argv[0] !== __FILE__) exit(1);
fwrite(STDOUT, fgets(STDIN));

include_once 'lib/helper.php';
include_once __DIR__ . '/lib/./helper.php';
$lib = __DIR__ . '/lib';
if (!is_dir($lib) || !is_file("$lib/helper.php") || file_exists("$lib/missing.php")
    || scandir($lib) !== ['.', '..', 'helper.php', 'unused.php']
    || get_included_files() !== [__FILE__, "$lib/helper.php"]) exit(2);
$ref = new ReflectionFunction('answer');
echo $ref->getFileName(), ":", $ref->getStartLine(), " ", answer(), "\n";
try { add(PHP_INT_MAX, 1); }
catch (TypeError $e) { echo $e->getMessage(), "\n"; }
fwrite(STDERR, "stderr\n");
exit(23);
"#;

const HELPER: &str = r#"<?php
function answer() { return add(40, 2); }
if ((include_once 'helper.php') !== true) exit(3);
"#;

fn check_cli(mut cmd: Command, cwd: &Path, source: &Path, stderr: &str) {
    let mut child = cmd
        .current_dir(cwd)
        .args(["serve", "-d", "display_errors=0", "-r", "two words", "--"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let pid = child.id();
    child.stdin.take().unwrap().write_all(b"stdin\n").unwrap();
    let result = child.wait_with_output().unwrap();
    assert_eq!(result.status.code(), Some(23), "{result:?}");
    let source = source.display();
    assert_eq!(
        String::from_utf8_lossy(&result.stdout),
        format!(
            "{pid} cli {}\n7 {source}/main.php|serve|-d|display_errors=0|-r|two words|--\n\
             stdin\n{source}/lib/helper.php:2 42\n\
             add(): Return value must be of type int, float returned\nshutdown\n",
            cwd.display()
        )
    );
    assert_eq!(String::from_utf8_lossy(&result.stderr), stderr);
}

#[test]
fn linked_cli_preserves_numeric_settings_without_the_build_environment() {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping embedded settings test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    let dir = tempfile::tempdir().unwrap();
    let entry = dir.path().join("settings.php");
    fs::write(
        &entry,
        r#"<?php
echo json_encode([gc_enabled(), error_reporting(), ini_get('zend.exception_ignore_args'),
    ini_get('zend.exception_string_param_max_len'), ini_get('assert.exception'),
    ini_get('memory_limit')]);
"#,
    )
    .unwrap();
    let output = dir.path().join("linked");
    let mut build = phpc();
    build
        .env("PHPC_EMBED_RUNTIME", runtime)
        .args(["standalone", "--embedded"]);
    for pair in [
        "zend.enable_gc=0",
        "error_reporting=4095",
        "zend.exception_ignore_args=1",
        "zend.exception_string_param_max_len=23",
        "assert.exception=1",
        "memory_limit=32M",
    ] {
        build.args(["-d", pair]);
    }
    let result = build.arg(&entry).arg(&output).output().unwrap();
    assert!(result.status.success(), "{result:?}");
    fs::remove_file(entry).unwrap();
    let run = Command::new(output).env_clear().output().unwrap();
    assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
    assert_eq!(run.stdout, br#"[false,4095,"1","23","1","32M"]"#);
}

#[test]
fn embedded_cli_runs_in_process_without_sources_or_scratch_files() {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping embedded CLI test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    let runtime = Path::new(&runtime).canonicalize().unwrap();
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let src = root.join("source");
    let cwd = root.join("caller");
    let dest = root.join("moved");
    fs::create_dir_all(src.join("lib")).unwrap();
    fs::create_dir(&cwd).unwrap();
    fs::create_dir(&dest).unwrap();
    fs::write(src.join("main.php"), MAIN).unwrap();
    fs::write(src.join("lib/helper.php"), HELPER).unwrap();
    fs::write(src.join("lib/unused.php"), "<?php exit(4);").unwrap();
    // Web discovery must not inspect unrelated files for CLI builds.
    fs::write(src.join("unrelated.js"), "<?php echo 'unclassified';").unwrap();

    let mut stock = Command::new("php");
    stock.arg("-n").arg(src.join("main.php"));
    check_cli(stock, &cwd, &src, "stderr\n");

    let build = |out: &str, extra: Option<&str>| {
        phpc()
            .current_dir(&src)
            .env("PHPC_EMBED_RUNTIME", &runtime)
            .args([
                "standalone",
                "--embedded",
                "main.php",
                out,
                "lib/helper.php",
                "lib/unused.php",
            ])
            .args(extra)
            .output()
            .unwrap()
    };
    fs::write(src.join("bad.php"), "<?php function broken(").unwrap();
    for module in ["bad.php", "missing.php"] {
        let result = build("tool", Some(module));
        assert!(!result.status.success(), "{result:?}");
        assert!(!src.join("tool").exists());
    }
    fs::write(src.join("existing"), b"keep").unwrap();
    let result = build("existing", None);
    assert!(!result.status.success(), "{result:?}");
    assert_eq!(fs::read(src.join("existing")).unwrap(), b"keep");

    let result = build("tool", None);
    assert!(result.status.success(), "{result:?}");
    let binary = dest.join("renamed tool");
    fs::rename(src.join("tool"), &binary).unwrap();
    fs::remove_dir_all(&src).unwrap();

    let mut embedded = Command::new(&binary);
    embedded
        .env_clear()
        .env("TMPDIR", root.join("nonexistent"))
        .env("PHPC_VM_TRACE", "1")
        .env("PHPC_TRACE", "1");
    check_cli(
        embedded,
        &cwd,
        Path::new("/__phpc__"),
        "phpc_vm main.php\nphpc_vm lib/helper.php\n\
         phpc_native_0 native\nphpc_native_0 fallback\nstderr\n",
    );
    assert_eq!(fs::read_dir(&cwd).unwrap().count(), 0);
    assert_eq!(fs::read_dir(&dest).unwrap().count(), 1);
    assert_eq!(fs::read_dir(&root).unwrap().count(), 2);
}

#[test]
fn embedded_entry_runs_code_before_halt_without_its_payload() {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping embedded halt test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let script = root.join("entry.php");
    let binary = root.join("tool");
    let build = |source: &str| {
        fs::write(&script, source).unwrap();
        Command::new(env!("CARGO_BIN_EXE_phpc"))
            .env("PHPC_EMBED_RUNTIME", &runtime)
            .args(["standalone", "--embedded"])
            .arg(&script)
            .arg(&binary)
            .output()
            .unwrap()
    };
    for reader in [
        "echo substr(file_get_contents($argv[0]), -4);",
        "$read = 'readfile'; $read($_SERVER['SCRIPT_FILENAME']);",
        "readfile(__FILE__);",
        "?>{<?php echo substr(file_get_contents($argv[0]), -4);",
    ] {
        let result = build(&format!("<?php {reader} __halt_compiler();DATA"));
        assert!(!result.status.success(), "{result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("may read it"),
            "{result:?}"
        );
        assert!(!binary.exists());
    }

    // Zend/tests/ns_080.phpt with PHP-looking bytes after the halt.
    let result = build(
        "<?php\nnamespace foo {\necho \"hi pharmacy\\n\";\n}\n__HALT_COMPILER();\n\
         namespace unprocessed {\necho \"PAYLOAD_MARKER\\n\";\n}\n?>\n===DONE===\n",
    );
    assert!(result.status.success(), "{result:?}");
    let stock = Command::new("php").arg("-n").arg(&script).output().unwrap();
    assert!(
        stock.status.success() && stock.stdout == b"hi pharmacy\n",
        "{stock:?}"
    );
    fs::remove_file(&script).unwrap();
    let moved = root.join("moved");
    fs::rename(&binary, &moved).unwrap();
    assert!(
        !fs::read(&moved)
            .unwrap()
            .windows(14)
            .any(|w| w == b"PAYLOAD_MARKER")
    );
    let run = Command::new(&moved).env_clear().output().unwrap();
    assert_eq!(run.status, stock.status, "{run:?}");
    assert_eq!(run.stdout, stock.stdout);
    assert!(run.stderr.is_empty(), "{run:?}");
}

#[test]
fn rejects_damaged_bytecode_before_entry() {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping embedded damage test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("entry.php");
    let binary = dir.path().join("tool");
    fs::write(&script, "<?php echo 'must never execute';").unwrap();
    let build = phpc()
        .env("PHPC_EMBED_RUNTIME", runtime)
        .args(["standalone", "--embedded"])
        .arg(&script)
        .arg(&binary)
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    #[cfg(target_os = "macos")]
    let layout = Command::new("otool")
        .arg("-l")
        .arg(&binary)
        .output()
        .unwrap();
    #[cfg(target_os = "macos")]
    let layout = String::from_utf8(layout.stdout).unwrap();
    #[cfg(target_os = "macos")]
    let offset = layout
        .split_once("sectname __phpc")
        .unwrap()
        .1
        .lines()
        .find_map(|line| line.trim().strip_prefix("offset "))
        .unwrap()
        .parse::<usize>()
        .unwrap();
    #[cfg(target_os = "linux")]
    let offset = {
        let sections = Command::new("objdump")
            .arg("-h")
            .arg(&binary)
            .output()
            .unwrap();
        let text = String::from_utf8(sections.stdout).unwrap();
        let row = text
            .lines()
            .find(|line| line.split_whitespace().nth(1) == Some(".phpc"))
            .unwrap();
        usize::from_str_radix(row.split_whitespace().nth(5).unwrap(), 16).unwrap()
    };
    let mut damaged = fs::read(&binary).unwrap();
    damaged[offset] ^= 0xff;
    fs::remove_file(script).unwrap();
    fs::write(&binary, damaged).unwrap();
    #[cfg(target_os = "macos")]
    let sign = Command::new("codesign")
        .args(["--force", "-s", "-"])
        .arg(&binary)
        .output()
        .unwrap();
    #[cfg(target_os = "macos")]
    assert!(sign.status.success(), "{sign:?}");
    let run = Command::new(binary).output().unwrap();
    assert_eq!(run.status.code(), Some(255), "{run:?}");
    let errors = format!(
        "{}{}",
        String::from_utf8_lossy(&run.stdout),
        String::from_utf8_lossy(&run.stderr)
    );
    assert!(
        errors.contains("phpc: invalid") && !errors.contains("must never execute"),
        "{errors}"
    );
}

#[test]
fn traced_storage_preserves_unseen_modules_and_lazy_directory_iteration() {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping module selection test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let src = root.join("source");
    let modules = [
        "lib/item.php",
        "lib/nested/b.php",
        "lib/nested/a.php",
        "lib-old/a.php",
        "lib.php",
    ];
    for name in modules {
        let path = src.join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(
            path,
            if name == "lib/item.php" {
                r#"<?php declare(strict_types=1);
class Entry { public function __construct(private int $value) {}
    public function cost(int $n): int { return $this->value * $n; } }
"#
            } else {
                "<?php return 9;"
            },
        )
        .unwrap();
    }
    fs::write(
        src.join("main.php"),
        r#"<?php
$dir = __DIR__.'/lib';
if (!is_dir($dir) || is_dir(__DIR__.'/li') || is_file($dir.'/item.php/')
    || realpath($dir.'/nested/../item.php') !== $dir.'/item.php') exit(10);
require $dir.'/item.php';
echo (new Entry(7))->cost(3), "\n";
if ($argc === 1) return;
if (scandir(__DIR__) !== ['.', '..', 'lib', 'lib-old', 'lib.php', 'main.php']
    || scandir($dir) !== ['.', '..', 'item.php', 'nested']) exit(11);
$a = opendir($dir);
$b = opendir($dir);
if (readdir($a) !== '.' || readdir($a) !== '..' || readdir($b) !== '.') exit(12);
if (array_map('basename', glob($dir.'/nested/*.php')) !== ['a.php', 'b.php']
    || array_map('basename', glob(__DIR__.'/lib*', GLOB_ONLYDIR)) !== ['lib', 'lib-old']) exit(13);
echo require $dir.'/nested/b.php';
"#,
    )
    .unwrap();
    let trace = root.join("modules.trace");
    let binary = root.join("tool");
    let build = |text: &str| {
        fs::write(&trace, text).unwrap();
        Command::new(env!("CARGO_BIN_EXE_phpc"))
            .env("PHPC_EMBED_RUNTIME", &runtime)
            .current_dir(&src)
            .args(["standalone", "--embedded"])
            .arg(format!("--raw-modules={}", trace.display()))
            .arg("main.php")
            .arg(&binary)
            .args(modules)
            .output()
            .unwrap()
    };
    for bad in [
        "",
        "phpc_native_0 native\n",
        "phpc_vm lib/missing.php\n",
        "phpc_vm ../main.php\n",
    ] {
        let output = build(bad);
        assert!(!output.status.success() && !binary.exists(), "{output:?}");
    }
    let output = build("phpc_vm main.php\nphpc_vm lib/item.php\nphpc_vm lib/item.php\n");
    assert!(output.status.success(), "{output:?}");
    fs::remove_dir_all(&src).unwrap();
    fs::remove_file(trace).unwrap();
    for cold in [false, true] {
        let mut cmd = Command::new(&binary);
        cmd.env_clear()
            .env("PHPC_MODULE_PROFILE", "1")
            .env("PHPC_TRACE", "1");
        if cold {
            cmd.arg("more");
        }
        let run = cmd.output().unwrap();
        assert!(run.status.success(), "{run:?}");
        assert_eq!(
            String::from_utf8_lossy(&run.stdout),
            if cold { "21\n9" } else { "21\n" }
        );
        let stderr = String::from_utf8(run.stderr).unwrap();
        let data = stderr
            .trim_end()
            .strip_prefix("phpc_native_0 native\nphpc_modules ")
            .unwrap();
        let report: serde_json::Value = serde_json::from_str(data).unwrap();
        assert_eq!(report["loads"], if cold { 3 } else { 2 });
        assert_eq!(report["directories"], if cold { 3 } else { 0 });
        assert_eq!(report["stored_bytes"] == report["image_bytes"], !cold);
    }
}

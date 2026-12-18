use std::fs;
use std::path::Path;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cwd: &Path, binary: &str, args: &[&str]) -> String {
    let output = Command::new(binary)
        .current_dir(cwd)
        .args(args)
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{args:?} {output:?}"
    );
    String::from_utf8(output.stdout).unwrap()
}

#[test]
fn relocated_glob_matches_php_without_the_source_tree() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    let src = cwd.join("src");
    let files = [
        "lib/z.php",
        "lib/a.php",
        "lib/helper.inc",
        "lib/.hidden.php",
        "lib/sub/b.php",
        "other/sub/c.php",
        ".private/x.php",
    ];
    for file in files {
        let path = src.join(file);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, "<?php throw new Exception('must stay lazy');").unwrap();
    }
    fs::write(cwd.join("external.php"), "<?php").unwrap();
    fs::write(
        src.join("main.php"),
        r#"<?php
declare(strict_types=1);
function show($value) { echo json_encode($value, JSON_UNESCAPED_SLASHES), "\n"; }
foreach ([
    ['', 0], ['/', 0], ['', GLOB_MARK], ['/', GLOB_MARK], ['', GLOB_ONLYDIR],
    ['/*', 0], ['/lib/*.php', 0], ['/lib/?.php', 0],
    ['/lib/[!z]*.php', 0], ['/lib/.*', 0], ['/.*', 0], ['/.p*/*.php', 0],
    ['/.*', GLOB_ONLYDIR | GLOB_MARK],
    ['/*/sub/*.php', 0], ['/lib/../lib/a.php', 0], ['/lib/*/', 0],
    ['/lib/*', GLOB_MARK], ['/lib/*', GLOB_ONLYDIR], ['/*', GLOB_ONLYDIR | GLOB_MARK],
    ['/lib/missing*', 0], ['/lib/missing*', GLOB_NOCHECK],
    ['/lib/missing*', GLOB_ONLYDIR | GLOB_NOCHECK],
    ['/lib/a.php', GLOB_ONLYDIR | GLOB_NOCHECK],
    ['/lib/\\*.php', 0], ['/lib/\\*.php', GLOB_NOESCAPE],
] as [$pattern, $flags]) show(glob(__DIR__.$pattern, $flags));
if (defined('GLOB_BRACE')) {
    show(glob(__DIR__.'/lib/{z,a,missing}.php', GLOB_BRACE));
    show(glob(__DIR__.'/{other,lib}/sub/*.{php,inc}', GLOB_BRACE));
    show(glob(__DIR__.'/lib/{absent,missing}.php', GLOB_BRACE | GLOB_NOCHECK));
}
$unsorted = glob(__DIR__.'/lib/*', GLOB_NOSORT);
sort($unsorted);
show($unsorted);
show(glob(getcwd().'/external*'));
show(glob('external*'));
show(@glob(__DIR__.'/*', -1));
try { glob(__DIR__."/\0"); } catch (ValueError $e) { show($e->getMessage()); }
if (__DIR__ === '/__phpc__') {
    // Parent components must never turn a virtual search into a host lookup.
    if (glob(__DIR__.'/../*') !== [] || glob(__DIR__.'/..'.getcwd().'/external*') !== []) exit(2);
    if (defined('GLOB_BRACE') && glob(__DIR__.'/'.str_repeat('{a,b}', 10), GLOB_BRACE) !== false) exit(3);
    if (glob(__DIR__.str_repeat('/.', 65).'/*') !== false) exit(4);
}
show(glob(__DIR__.'/lib/a.php'));
"#,
    )
    .unwrap();
    let stock = run(cwd, "php", &["-n", "src/main.php"]);
    let expected = stock.replace(src.canonicalize().unwrap().to_str().unwrap(), "/__phpc__");
    assert!(expected.contains(r#"["/__phpc__/lib/a.php","/__phpc__/lib/z.php"]"#));
    let mut args = vec!["pack", "src/main.php", "bundle"];
    args.extend(files);
    run(cwd, PHPC, &args);
    fs::remove_dir_all(src).unwrap();
    assert_eq!(run(cwd, PHPC, &["exec", "bundle"]), expected);
}

#[test]
fn local_glob_sees_unpacked_files_at_execution_time() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    fs::write(
        cwd.join("main.php"),
        r#"<?php echo json_encode([glob(__DIR__.'/*.php'), glob('/__phpc__/*.php')]);"#,
    )
    .unwrap();
    run(cwd, PHPC, &["pack", "--local", "main.php", "bundle"]);
    fs::write(cwd.join("later.php"), "<?php").unwrap();
    let stock = run(cwd, "php", &["-n", "main.php"]);
    assert!(stock.contains("later.php"));
    assert_eq!(run(cwd, PHPC, &["exec", "bundle"]), stock);
}

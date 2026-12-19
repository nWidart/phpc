use std::fs;
use std::process::Command;

const FUNCTION: &str = r#"function fold($n, mixed $seed): array {
    echo 'before';
    $sum = $seed;
    for ($i = 0; $i < $n; ++$i) {
        $sum += $i;
    }
    echo 'after';
    return [$sum, $i];
}"#;

const SWITCH: &str = "PHPC_BOUNDED_REDUCTION";

fn compare(source: &str, paths: &[&str]) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("entry.php"), source).unwrap();
    let stock = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", "entry.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let run = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(dir.path())
        .env(SWITCH, "1")
        .env("PHPC_TRACE", "1")
        .args(["run", "entry.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}");
    assert_eq!(run.stdout, stock.stdout, "{run:?} vs {stock:?}");
    let expected: String = paths
        .iter()
        .map(|p| format!("phpc_native_0 {p}\n"))
        .collect();
    assert_eq!(String::from_utf8(run.stderr).unwrap(), expected);
}

#[test]
fn only_the_loop_is_opted_in() {
    let dir = tempfile::tempdir().unwrap();
    let source = format!("<?php declare(strict_types=1);\n{FUNCTION}");
    let file = dir.path().join("entry.php");
    fs::write(&file, &source).unwrap();
    let inspect = |enabled| {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
        cmd.env_remove(SWITCH);
        if enabled {
            cmd.env(SWITCH, "1");
        }
        let output = cmd.arg("inspect").arg(&file).output().unwrap();
        assert!(output.status.success(), "{output:?}");
        serde_json::from_slice::<serde_json::Value>(&output.stdout).unwrap()
    };
    assert_eq!(inspect(false), serde_json::json!([]));
    let kernels = inspect(true);
    assert_eq!(kernels.as_array().unwrap().len(), 1);
    assert_eq!(kernels[0]["operation"], "checked_loop");
    assert_eq!(kernels[0]["operands"], serde_json::json!(["$n", "$sum"]));
    let start = source.find("for (").unwrap();
    let end = source.find("}\n    echo").unwrap() + 1;
    assert_eq!(
        kernels[0]["on_overflow"]["zend_bytes"],
        serde_json::json!([start, end])
    );
}

#[test]
fn commit_sum_and_index_or_replay_with_the_original_inputs() {
    compare(
        &format!(
            r#"<?php declare(strict_types=1);
{FUNCTION}
$r = new ReflectionFunction('fold');
var_dump($r->getStartLine(), $r->getEndLine(), __LINE__);
foreach ([
    [5, -4], [0, PHP_INT_MAX], [PHP_INT_MIN, PHP_INT_MIN],
    [65536, 0], [65537, 0], [4, PHP_INT_MAX - 6], [4, PHP_INT_MAX - 5],
    ['4', 9], [3, '10'], [0, 'unchanged'], [3, 0.5]
] as [$n, $seed]) {{
    var_dump(fold(seed: $seed, n: $n));
}}
set_error_handler(function ($level, $message, $file, $line) {{
    var_dump($level, $message, $file, $line);
}});
var_dump(fold(3, '10x'));
restore_error_handler();
$original = 5;
$alias =& $original;
var_dump(fold($alias, $alias), $original, $alias);
foreach ([[3, []], [PHP_INT_MAX, 'invalid']] as [$n, $seed]) {{
    try {{
        fold($n, $seed);
        throw new Exception('expected addition to fail');
    }} catch (TypeError $e) {{
        var_dump($e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
    }}
}}
"#
        ),
        &[
            "native", "native", "native", // positive and empty
            "native", "fallback", // trip cap and one beyond
            "native", "fallback", // exact maximum and late overflow
            "fallback", "fallback", "fallback", "fallback", // dynamic inputs
            "fallback", // warning
            "native",   // caller alias passed by value
            "fallback", "fallback", // exceptions
        ],
    );
}

#[test]
fn typed_binding_scratch_collisions_and_output_handlers_stay_in_php() {
    let function = FUNCTION
        .replace("($n, mixed $seed)", "(int $n, int $seed)")
        .replace("$sum", "$__phpc_result")
        .replace("$i", "$__phpc_result_");
    compare(
        &format!(
            r#"<?php declare(strict_types=1);
namespace Example;
{function}
try {{ fold('4', 3); }} catch (\TypeError $e) {{ var_dump($e->getMessage(), $e->getLine()); }}
ob_start(function ($s) {{
    static $calls = 0;
    ++$calls;
    return "[$calls:$s]";
}}, 1);
$result = fold(4, 3);
ob_end_flush();
var_dump($result);
"#
        ),
        &["native"],
    );
}

#[test]
fn reject_observation_aliases_and_other_control_flow() {
    let mut source = "<?php declare(strict_types=1);\n".to_string();
    for (id, (from, to)) in [
        ("mixed $seed", "mixed &$seed"),
        ("$sum = $seed;", "$sum =& $seed;"),
        ("$sum = $seed;", "global $sum; $sum = $seed;"),
        ("$sum = $seed;", "$sum = $seed; $ref =& $sum;"),
        ("$sum = $seed;", "$sum = $seed; $i =& $sum;"),
        ("$sum = $seed;", "$sum = $seed; ${'i'} = 7;"),
        ("$sum += $i;", "$sum += abs($i);"),
        ("$sum += $i;", "echo $i; $sum += $i;"),
        ("$sum += $i;", "if ($i == 1) break; $sum += $i;"),
        ("$sum += $i;", "continue;"),
        ("$sum += $i;", "return [$sum, $i];"),
        ("$sum += $i;", "$sum += $i; --$n;"),
        ("$sum += $i;", "$sum += $i; ++$i;"),
        ("$i < $n", "$i <= $n"),
        ("$i = 0", "$i = 1"),
        ("++$i", "$i += 2"),
        (
            "echo 'after';",
            "echo 'after'; var_dump(get_defined_vars());",
        ),
        ("echo 'before';", "goto skip; echo 'before'; skip:"),
        ("echo 'before';", "try { echo 'before'; } finally {}"),
    ]
    .into_iter()
    .enumerate()
    {
        let name = format!("rejected{id}");
        let function = FUNCTION.replace("fold", &name).replace(from, to);
        source.push_str(&format!(
            "{function}\n$seed = 3; var_dump({name}(3, $seed), $seed);\n"
        ));
    }
    for (id, local) in ["$seed", "$n", "$sum", "$_GET"].into_iter().enumerate() {
        let name = format!("collision{id}");
        let function = FUNCTION.replace("fold", &name).replace("$i", local);
        source.push_str(&format!("{function}\nvar_dump({name}(0, 3));\n"));
    }
    source.push_str(&format!(
        "class Holder {{ {FUNCTION} }}\nvar_dump((new Holder)->fold(3, 4));\n"
    ));
    source.push_str(&format!(
        "declare(ticks=1);\n{FUNCTION}\nvar_dump(fold(3, 4));"
    ));
    compare(&source, &[]);
}

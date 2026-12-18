use super::*;

#[test]
fn build_emits_only_the_binding_guards_used_by_the_module() {
    for (function, method) in [(false, false), (true, false), (false, true), (true, true)] {
        let tmp = tempfile::tempdir().unwrap();
        let dir = tmp.path();
        let first = if function { r"\fee($i)" } else { "$i * 2" };
        let second = if method { r"\Rate::line($i)" } else { "$i * 3" };
        let source = format!(
            r#"<?php declare(strict_types=1);
function bill(int $n, int $seed): int {{
    $sum = $seed;
    for ($i = 1; $i <= $n; ++$i) {{ $sum += {first}; }}
    return $sum;
}}
class Basket {{ public static function quote(int $n): int {{
    $sum = 0;
    for ($i = 1; $i <= $n; ++$i) {{ $sum += {second}; }}
    return $sum;
}}
}}
try {{ var_dump(bill(4, 0)); }} catch (Error $e) {{ echo $e->getMessage(); }}
require __DIR__.'/rates.php';
var_dump(bill(4, 0), Basket::quote(4));
"#
        );
        let rates = r"<?php declare(strict_types=1);
function fee(int $x): int { return $x * 2; }
class Rate { public static function line(int $x): int { return $x * 3; } }
";
        let out = dir.join("out");
        fs::create_dir(&out).unwrap();
        let mut units = Vec::new();
        for (name, php) in [("main.php", source.as_str()), ("rates.php", rates)] {
            fs::write(dir.join(name), php).unwrap();
            units.push((
                name,
                out.join(name),
                crate::frontend::parse(php.into()).unwrap(),
            ));
        }
        let program = link_units(units, false).unwrap();
        build_module(&program, &out, Target::Reusable, Mode::Off).unwrap();
        let c = fs::read_to_string(dir.join("out/native.c")).unwrap();
        for (helper, needed) in [
            ("phpc_wrapper", function || method),
            ("phpc_bound", function),
            ("phpc_static_bound", method),
        ] {
            assert_eq!(
                c.matches(&format!("static inline bool {helper}(")).count(),
                usize::from(needed),
                "{helper} in {first}, {second}"
            );
        }
        let stock = Command::new("php")
            .current_dir(dir)
            .args(["-n", "main.php"])
            .output()
            .unwrap();
        let compiled = Command::new("php")
            .current_dir(dir)
            .env("PHPC_TRACE", "1")
            .args(["-n", "-d", "extension=out/native.so", "out/main.php"])
            .output()
            .unwrap();
        assert!(
            stock.status.success() && stock.stderr.is_empty(),
            "{stock:?}"
        );
        assert!(compiled.status.success(), "{compiled:?}");
        assert_eq!(compiled.stdout, stock.stdout);
        let first_call = if function { "fallback" } else { "native" };
        assert_eq!(
            String::from_utf8_lossy(&compiled.stderr),
            format!("phpc_native_0 {first_call}\nphpc_native_0 native\nphpc_native_1 native\n")
        );
    }
}

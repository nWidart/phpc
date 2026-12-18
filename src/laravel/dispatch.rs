use super::Sources;
use super::{Result, checked, insert};
use std::fs;

const DEPENDENCIES: &str =
    "vendor/laravel/framework/src/Illuminate/Routing/ResolvesRouteDependencies.php";
const REQUEST: &str = "vendor/laravel/framework/src/Illuminate/Http/Request.php";

pub(super) fn specialize(root: Sources<'_>) -> Result<()> {
    for (path, hash) in [
        (
            "Routing/CallableDispatcher",
            "78ca9a933d030cf3409544aca0ebbdce6271efe12ede673332e09ce5f43697bd",
        ),
        (
            "Container/Util",
            "61762b6832c5da1434e6ca6472688c4aa934fd0af130a2fc967ff0401f43ef5b",
        ),
        (
            "Reflection/Reflector",
            "74e934823eaa2b466ca3d14c0bd0eddaba111305207d5e3473c76fc6d14dafd4",
        ),
        (
            "Collections/Arr",
            "9da6dc4a87f77d70a3cb5f341ff712954ef7490fb8b28a45504ac37e80e819ed",
        ),
        (
            "Collections/Collection",
            "0ec2569624f63c1693bb50a46a50a48263a2b8b92740d09355fd4e45090a840b",
        ),
        (
            "Collections/Traits/EnumeratesValues",
            "591e3ad2dc361d086d38ce362707919bbb0565a784f5234fe89bfc7855716e0b",
        ),
        (
            "Support/Str",
            "007c2964dcc5209ef24f85e58125237665dfc8cd92fb047d63b298288117ff62",
        ),
    ] {
        checked(
            root,
            &format!("vendor/laravel/framework/src/Illuminate/{path}.php"),
            hash,
        )?;
    }
    let mut dependencies = checked(
        root,
        DEPENDENCIES,
        "28c0aaebb8256b96c4c91fde380781f451c2dadc50076623ad1035acbab81717",
    )?;
    let mut request = checked(
        root,
        REQUEST,
        "76a0e8fd401b995f9bdd1ef73381bbd89e0bd30c55ab6752474d26f4b6af22b8",
    )?;
    rewrite_dependencies(&mut dependencies)?;
    rewrite_patterns(&mut request)?;
    fs::write(root.path.join(DEPENDENCIES), dependencies)?;
    fs::write(root.path.join(REQUEST), request)?;
    println!("Laravel callable dependencies and request patterns enabled");
    Ok(())
}

fn rewrite_dependencies(source: &mut String) -> Result<()> {
    let site = source
        .find("return $parameter->isDefaultValueAvailable()")
        .ok_or("missing route dependency construction site")?;
    source.insert_str(site, "phpcRouteMake: ");
    insert(
        source,
        "protected function transformDependency(ReflectionParameter $parameter, $parameters, $skippableValue)\n    {",
        include_str!("dependency.php.in"),
    )
}

fn rewrite_patterns(source: &mut String) -> Result<()> {
    for (name, method) in [("is", "decodedPath"), ("fullUrlIs", "fullUrl")] {
        insert(
            source,
            &format!("public function {name}(...$patterns)\n    {{"),
            &include_str!("pattern.php.in").replace("PHPC_METHOD", method),
        )?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use std::process::Command;

    #[test]
    fn fast_dependencies_preserve_make_site_and_skip_unsupported_parameters() {
        let mut source = r#"namespace Illuminate\Routing;
use ReflectionParameter;
class Arr {}
class Reflector {}
class Util {}
class Item {}
class CallableDispatcher {
    public $container;
    protected function transformDependency(ReflectionParameter $parameter, $parameters, $skippableValue)
    {
        return "fallback";
        if (false) {
            return $parameter->isDefaultValueAvailable() ? "default" : $this->container->make($className);
        }
    }
    function run($fn, $values = []) {
        return $this->transformDependency((new \ReflectionFunction($fn))->getParameters()[0], $values, 'skip');
    }
}
$d = new CallableDispatcher;
$d->container = new class {
    public $calls = 0;
    function make($type) {
        ++$this->calls;
        return [$type, debug_backtrace(DEBUG_BACKTRACE_IGNORE_ARGS, 1)[0]['line']];
    }
};
$f = fn(Item $a) => null;
if ($d->run($f) !== [Item::class, 13] || $d->run($f, [new Item]) !== 'skip'
    || $d->run(fn(?string $a = null) => null) !== 'skip') exit(1);
spl_autoload_register(function () { throw new \Exception('premature autoload'); });
foreach ([fn(Unknown $a) => null, fn(Item &$a) => null, fn(Item ...$a) => null,
          fn(?Item $a = null) => null, fn(#[Unknown] Item $a) => null,
          fn(Item|string $a) => null] as $fn) {
    if ($d->run($fn) !== 'fallback') exit(2);
}
$other = new class extends CallableDispatcher {};
if ($other->run($f) !== 'fallback' || $d->container->calls !== 1) exit(3);
"#.to_owned();
        let lines = source.lines().count();
        super::rewrite_dependencies(&mut source).unwrap();
        assert_eq!(lines, source.lines().count());
        run(
            &source,
            "phpc_dispatch dependency Illuminate\\Routing\\Item\n".repeat(2),
        );
    }

    #[test]
    fn single_string_patterns_read_live_values_and_preserve_dynamic_fallback() {
        let mut source = r#"class Collection {}
class Str { static function is($pattern, $value) { return $pattern === $value; } }
class Request {
    public $path = "a";
    function decodedPath() { return $this->path; }
    function fullUrl() { return "https://a/".$this->path; }
    public function is(...$patterns)
    {
        return "fallback";
    }
    public function fullUrlIs(...$patterns)
    {
        return "fallback";
    }
}
$r = new Request;
if ($r->is("a") !== true || $r->fullUrlIs("https://a/a") !== true) exit(1);
$r->path = 'b';
if ($r->is("a") !== false || $r->fullUrlIs("https://a/b") !== true) exit(2);
$custom = new class extends Request {};
foreach ([$r->is(), $r->is(["b"]), $r->is("a", "b"), $r->is(named:"b"), $custom->is("b")] as $v) {
    if ($v !== "fallback") exit(3);
}
"#
        .to_owned();
        super::rewrite_patterns(&mut source).unwrap();
        run(
            &source,
            "phpc_dispatch decodedPath\nphpc_dispatch fullUrl\n".repeat(2),
        );
    }

    fn run(source: &str, traces: String) {
        let output = Command::new("php")
            .args(["-n", "-r", source])
            .env("PHPC_DISPATCH_TRACE", "1")
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stdout.is_empty(),
            "{output:?}"
        );
        assert_eq!(String::from_utf8_lossy(&output.stderr), traces);
    }
}

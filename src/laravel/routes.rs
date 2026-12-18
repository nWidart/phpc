use super::Sources;
use super::{Result, checked, insert};
use std::fs;

const ROUTE: &str = "laravel/framework/src/Illuminate/Routing/Route.php";
const ROUTE_HASH: &str = "09c9362619252a9f8cde31dc5ded6fd19fc0e38dafae711903aa17bb71169f2b";

pub(super) fn specialize_gather(root: Sources<'_>) -> Result<()> {
    let path = format!("vendor/{ROUTE}");
    let mut route = checked(root, &path, ROUTE_HASH)?;
    if matches!(root.revision, super::Revision::Eight | super::Revision::Ten) {
        println!(
            "Laravel middleware priority ordering enabled, retaining framework controller exclusions"
        );
        return Ok(());
    }
    // Run the original attribute lookups, including parents and autoloading.
    // Avoid the collection chain only when there is nothing to instantiate.
    let lookup = "$reflectionMethod->getAttributes(WithoutMiddleware::class, ReflectionAttribute::IS_INSTANCEOF)";
    let site = format!("return $attributes->merge(\n            {lookup}");
    let start = route
        .find(&site)
        .ok_or("missing controller exclusion site")?;
    let code = format!(
        "$phpcExcluded = {lookup}; if ($this::class === self::class && $phpcExcluded === [] && $attributes->isEmpty()) return [];\n        return $attributes->merge($phpcExcluded"
    );
    route.replace_range(start..start + site.len(), &code);
    fs::write(root.path.join(path), route)?;
    println!("Laravel middleware priority ordering and controller exclusions enabled");
    Ok(())
}

pub(super) fn specialize(root: Sources<'_>) -> Result<()> {
    const ABSTRACT: &str =
        "vendor/laravel/framework/src/Illuminate/Routing/AbstractRouteCollection.php";
    const COLLECTION: &str = "vendor/laravel/framework/src/Illuminate/Routing/RouteCollection.php";
    const COMPILED: &str =
        "vendor/laravel/framework/src/Illuminate/Routing/CompiledRouteCollection.php";
    let mut compiled = checked(
        root,
        COMPILED,
        "8a1e6412285262cc4c0a4f23733760267f647c93f7b31f10c55097404481b19d",
    )?;
    let mut abstract_routes = checked(
        root,
        ABSTRACT,
        "38a38b67d6b0108534bcd2355286efe597233603abbab88fb84813728ef47ab1",
    )?;
    let mut routes = checked(
        root,
        COLLECTION,
        "e7941f59abecc21e0cc085c3dcc1adc82d3413a9f5cbfdfa4821001d4e34f2b1",
    )?;
    for (file, hash) in [
        (ROUTE, ROUTE_HASH),
        (
            "laravel/framework/src/Illuminate/Routing/Matching/UriValidator.php",
            "fc2719e907d4f933aaf0b74bbe2bbdd929bf4a90720d14d684ba19aeb10afdbc",
        ),
        (
            "laravel/framework/src/Illuminate/Http/Request.php",
            "76a0e8fd401b995f9bdd1ef73381bbd89e0bd30c55ab6752474d26f4b6af22b8",
        ),
        (
            "symfony/http-foundation/Request.php",
            "efe76baf1db476b1c3c33c3f53968880a272f2ad5917e093dea640ce259bfcb9",
        ),
        (
            "symfony/routing/CompiledRoute.php",
            "53cf838e3ab8e962fe156bdd07c7a4219ad93cbb7fac54a9dba50b06f317e7f9",
        ),
    ] {
        checked(root, &format!("vendor/{file}"), hash)?;
    }
    // With no domain routes the array union copies the whole method table.
    insert(
        &mut routes,
        "public function get($method = null)\n    {",
        r"<?php if ($this::class === self::class && \is_string($method) && !isset($this->domainRoutes[$method])) return $this->routes[$method] ?? [];",
    )?;
    insert(
        &mut compiled,
        "public function get($method = null)\n    {",
        include_str!("compiled-routes.php.in"),
    )?;
    insert_scan(&mut abstract_routes)?;
    fs::write(root.path.join(COMPILED), compiled)?;
    fs::write(root.path.join(ABSTRACT), abstract_routes)?;
    fs::write(root.path.join(COLLECTION), routes)?;
    println!("Laravel route scan enabled");
    Ok(())
}

fn insert_scan(source: &mut String) -> Result<()> {
    insert(
        source,
        "$fallbackRoute = null;",
        include_str!("routes.php.in"),
    )?;
    insert(
        source,
        "foreach ($routes as $route) {",
        include_str!("route-step.php.in"),
    )
}

#[cfg(test)]
mod tests {
    use std::process::Command;

    #[test]
    fn warm_scan_only_skips_proven_misses() {
        // Count calls to the original matcher. A possible hit can have
        // effects even if a later validator ultimately rejects the route.
        let mut source = r#"<?php
namespace Symfony\Component\Routing {
    class CompiledRoute {
        function __construct(public $regex) {}
        function getRegex() { return $this->regex; }
    }
}
namespace Illuminate\Routing\Matching { class UriValidator {} }
namespace Illuminate\Routing {
    class Request {
        function getPathInfo() { return '/%30///'; }
    }
    class Route {
        static $validators, $seen;
        function __construct(public $key, public $compiled) {}
        function matches() {
            self::$seen[] = $this->key;
            if ($this->key === 3) self::$validators = [];
            return $this->key === 5;
        }
    }
    class RouteCollection {
        function scan($routes, $request) {
            $fallbackRoute = null;
            foreach ($routes as $route) {
                if ($route->matches()) return $route;
            }
        }
    }
    function run($routes, $expected, $request = new Request) {
        Route::$seen = [];
        $hit = (new RouteCollection)->scan($routes, $request);
        if ($hit !== $routes[5] || Route::$seen !== $expected) exit(1);
    }
    $routes = [];
    for ($i = 0; $i < 8; ++$i) {
        $routes[] = new Route($i, new \Symfony\Component\Routing\CompiledRoute($i === 3 ? '~^/0$~' : '~^/other$~'));
    }
    $standard = [new Matching\UriValidator];
    Route::$validators = $standard;
    run($routes, [3,4,5]);
    run($routes, [0,1,2,3,4,5]);
    Route::$validators = $standard;
    run($routes, [0,1,2,3,4,5], new class extends Request {});
    Route::$validators = $standard;
    $routes[1]->compiled = null;
    run($routes, [1,2,3,4,5]);
    Route::$validators = $standard;
    $routes[0]->compiled->regex = '~bad';
    $warnings = 0;
    set_error_handler(function () use (&$warnings) { ++$warnings; return true; });
    run($routes, [1,2,3,4,5]);
    if ($warnings !== 1) exit(2);
}
"#.to_owned();
        super::insert_scan(&mut source).unwrap();
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("routes.php");
        std::fs::write(&file, source).unwrap();
        let out = Command::new("php")
            .arg("-n")
            .arg(file)
            .env("PHPC_ROUTE_TRACE", "1")
            .output()
            .unwrap();
        assert!(out.status.success() && out.stdout.is_empty(), "{out:?}");
        assert_eq!(out.stderr, b"phpc_route scan 8\n".repeat(3));
    }
}

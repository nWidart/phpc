// Opt-in specialization of the two audited Laravel 13.46.0 container paths.
// Only the staged copies change. Preserve source line numbers for exceptions.
use crate::{Result, digest};
use std::fs;
use std::path::Path;

const APP: &str = "vendor/laravel/framework/src/Illuminate/Foundation/Application.php";
const CONTAINER: &str = "vendor/laravel/framework/src/Illuminate/Container/Container.php";
const APP_HASH: &str = "3f630d948d1b57220bfdc3e1f034ba331016d3e33f59762e4b2cd51d35f6d17f";
const CONTAINER_HASH: &str = "f9d84127dfb36836a5b54c6c1620f12cfb8a794e516e3c2b2f9c06999c9c359f";

fn checked(root: &Path, file: &str, hash: &str) -> Result<String> {
    let source = fs::read_to_string(root.join(file))
        .map_err(|e| format!("--laravel-di requires {file}: {e}"))?;
    if digest(source.as_bytes()) != hash {
        return Err(format!("--laravel-di requires the original Laravel 13.46.0 {file}").into());
    }
    Ok(source)
}

fn insert(source: &mut String, marker: &str, template: &str) -> Result<()> {
    let code = template
        .strip_prefix("<?php")
        .unwrap()
        .lines()
        .map(str::trim)
        .filter(|line| !line.starts_with("//"))
        .collect::<Vec<_>>()
        .join(" ");
    let pos = source
        .find(marker)
        .ok_or("missing Laravel DI insertion point")?;
    source.insert_str(pos + marker.len(), &code);
    Ok(())
}

pub fn specialize(root: &Path) -> Result<()> {
    let mut app = checked(root, APP, APP_HASH)?;
    let mut container = checked(root, CONTAINER, CONTAINER_HASH)?;
    insert(
        &mut app,
        "public function make($abstract, array $parameters = [])\n    {",
        include_str!("laravel/make.php.in"),
    )?;
    let load = "$this->loadDeferredProviderIfNeeded($abstract = $this->getAlias($abstract));";
    let guard = r"if ($this::class !== self::class || !\is_string($abstract) || isset($this->aliases[$abstract]) || isset($this->deferredServices[$abstract])) ";
    app = app.replace(load, &format!("{guard}{load}"));
    insert(
        &mut container,
        "protected function resolve($abstract, $parameters = [], $raiseEvents = true)\n    {",
        include_str!("laravel/resolve.php.in"),
    )?;
    let build = container
        .find("$object = $this->isBuildable($concrete, $abstract)")
        .ok_or("missing Laravel build site")?;
    container.insert_str(build, "phpcBuild: ");
    insert(
        &mut container,
        "public function build($concrete)\n    {",
        include_str!("laravel/build.php.in"),
    )?;
    insert(
        &mut container,
        "$constructor = $reflector->getConstructor();",
        include_str!("laravel/learn.php.in"),
    )?;
    // Use the original constructor site so exceptions keep their location.
    let site = "$reflector->getAttributes(), $instance = new $concrete(...$instances)";
    let pos = container
        .find(site)
        .ok_or("missing Laravel constructor site")?;
    let call = container[..pos]
        .rfind("$this->fireAfterResolvingAttributeCallbacks(")
        .ok_or("missing Laravel callback site")?;
    container.replace_range(
        pos..pos + site.len(),
        "$reflector?->getAttributes() ?? [], $instance = new $concrete(...$instances)",
    );
    container.insert_str(call, "phpcConstruct: ");
    fs::write(root.join(APP), app)?;
    fs::write(root.join(CONTAINER), container)?;
    println!("Laravel DI enabled for 13.46.0");
    Ok(())
}

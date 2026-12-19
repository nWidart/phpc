// Composer applications need a physical tree for autoloading, stat, directory
// scans and views. Keep this mode separate from explicit bytecode bundles.
use crate::{Result, backend, frontend};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::process::Command;

#[derive(Serialize, Deserialize)]
pub struct Project {
    pub entry: String,
    // Exact paths a resource policy added after automatic discovery.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub included: Vec<String>,
    pub packages: Vec<String>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub native_packages: BTreeSet<String>,
    pub files: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    reachability: Option<serde_json::Value>,
    #[cfg(any(target_os = "macos", target_os = "linux"))]
    #[serde(default, skip_serializing)]
    pub priorities: BTreeMap<String, u32>,
    pub warnings: Vec<String>,
    #[serde(skip_serializing)]
    pub extensions: BTreeMap<String, Vec<String>>,
    #[serde(skip_serializing)]
    pub required_code: std::collections::BTreeSet<String>,
    #[cfg(any(target_os = "macos", target_os = "linux"))]
    #[serde(skip_serializing)]
    pub vendor_classes: Vec<String>,
    #[serde(skip)]
    pub root: PathBuf,
}

// Exact paths a reviewed resource policy adds to discovery, and its
// extensionless modules so an added script is scanned like PHP. Discovery
// validates each path itself, so callers never widen the inventory unchecked.
#[derive(Default, Serialize)]
pub struct Additions {
    pub include: Vec<String>,
    pub modules: Vec<String>,
}

pub fn discover(entry: &Path) -> Result<Project> {
    discover_with(entry, &Default::default(), &Default::default())
}

pub fn discover_with(
    entry: &Path,
    extensions: &crate::extensions::Selection,
    include: &Additions,
) -> Result<Project> {
    inspect(entry, extensions, "default", false, include)
}

#[cfg(any(target_os = "macos", target_os = "linux"))]
pub fn discover_web(entry: &Path, include: &Additions) -> Result<Project> {
    inspect(entry, &Default::default(), "web", false, include)
}

pub fn reachability(entry: &Path, extensions: &crate::extensions::Selection) -> Result<Project> {
    inspect(
        entry,
        extensions,
        "reachability",
        false,
        &Default::default(),
    )
}

#[cfg(any(target_os = "macos", target_os = "linux"))]
pub fn discover_for_budget(entry: &Path, web: bool, include: &Additions) -> Result<Project> {
    inspect(
        entry,
        &Default::default(),
        if web { "web" } else { "default" },
        true,
        include,
    )
}

fn scanner(analysis: bool) -> std::borrow::Cow<'static, str> {
    let script = include_str!("discover.php").strip_prefix("<?php").unwrap();
    if !analysis {
        return script.into();
    }
    let helpers = include_str!("reachability.php")
        .strip_prefix("<?php")
        .unwrap();
    format!("{script}\n{helpers}").into()
}

// Only pass the validated inventory to the scanner. Include expressions never
// supply a new filesystem path, even if they refer outside the entry directory.
#[cfg(any(target_os = "macos", target_os = "linux"))]
pub fn explicit_priorities(
    entry: &Path,
    app: &crate::vm::Compiled,
) -> Result<BTreeMap<String, u32>> {
    let result = Command::new("php")
        .current_dir(entry.parent().ok_or("missing entry directory")?.join("."))
        .args([
            "-n",
            "-d",
            "display_errors=stderr",
            "-r",
            &scanner(true),
            "--",
            &app.entry,
            "explicit",
        ])
        .args(app.modules.keys())
        .output()?;
    if !result.status.success() || !result.stderr.is_empty() {
        return Err(format!(
            "module scan failed: {}",
            String::from_utf8_lossy(&result.stderr).trim()
        )
        .into());
    }
    Ok(serde_json::from_slice(&result.stdout)?)
}

fn inspect(
    entry: &Path,
    extensions: &crate::extensions::Selection,
    mode: &str,
    budget: bool,
    include: &Additions,
) -> Result<Project> {
    let entry = entry
        .canonicalize()
        .map_err(|e| format!("cannot read {}: {e}", entry.display()))?;
    let root = entry
        .ancestors()
        .skip(1)
        .find(|dir| dir.join("composer.json").is_file())
        .ok_or("no composer.json above entry")?;
    let script = scanner(budget || mode == "reachability");
    let mut php = Command::new("php");
    php.arg("-n");
    extensions.configure(&mut php);
    let result = php
        .current_dir(root)
        .args(["-d", "display_errors=stderr", "-r", &script, "--"])
        .arg(entry.strip_prefix(root)?)
        .arg(mode)
        .arg(if budget { "budget" } else { "full" })
        .args(
            (!include.include.is_empty())
                .then(|| serde_json::to_string(include))
                .transpose()?,
        )
        .output()?;
    if !result.status.success() || !result.stderr.is_empty() {
        return Err(format!(
            "Composer discovery failed: {}",
            String::from_utf8_lossy(&result.stderr).trim()
        )
        .into());
    }
    let mut project: Project = serde_json::from_slice(&result.stdout)?;
    project.root = root.to_owned();
    for file in &project.files {
        if file.is_empty()
            || Path::new(file)
                .components()
                .any(|c| !matches!(c, Component::Normal(_)))
        {
            return Err(format!("invalid project path: {file}").into());
        }
    }
    let mut requested = include.include.clone();
    requested.sort();
    if project.included != requested {
        return Err("Composer discovery ignored the policy include list".into());
    }
    if !project.files.contains(&project.entry) {
        return Err("missing project entry".into());
    }
    Ok(project)
}

pub fn build(entry: &Path, out: &Path, laravel: crate::laravel::Mode) -> Result<()> {
    let project = discover(entry)?;
    crate::create_output(out)?;
    project
        .stage(out, backend::Target::Reusable, laravel)
        .map(|_| ())
}

pub fn build_profiled(entry: &Path, out: &Path, profile: &Path) -> Result<()> {
    let project = discover(entry)?;
    // The linker validates the ordered candidates after source discovery.
    // Keep even copied resources private until the entire build succeeds.
    let parent = out
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let scratch = tempfile::tempdir_in(parent)?;
    project.stage_with_profile(
        scratch.path(),
        backend::Target::Reusable,
        crate::laravel::Mode::Off,
        Some(profile),
    )?;
    if out.try_exists()? {
        return Err(format!("cannot create {}: output already exists", out.display()).into());
    }
    fs::rename(scratch.path(), out)?;
    Ok(())
}

impl Project {
    // An installed library can ship optional scripts for another PHP
    // version. Leave them to Zend if our tokenizer cannot parse them.
    pub fn vendor_unit(&self, file: &str) -> Result<Option<frontend::Unit>> {
        let Some(path) = file.strip_prefix("vendor/") else {
            return Ok(None);
        };
        // Require an exact vendor/package boundary and exclude nested installs.
        let Some((end, _)) = path.match_indices('/').nth(1) else {
            return Ok(None);
        };
        if !self.native_packages.contains(&path[..end])
            || path[end..].contains("/vendor/")
            || !file.ends_with(".php")
            || file.ends_with(".blade.php")
        {
            return Ok(None);
        }
        let bytes = fs::read(self.root.join(file))?;
        let Ok(source) = String::from_utf8(bytes) else {
            return Ok(None);
        };
        if !source.starts_with("<?php") || !source.contains("strict_types") {
            return Ok(None);
        }
        let Some(mut unit) = frontend::parse_for_run(source)? else {
            return Ok(None);
        };
        unit.vendor = true;
        Ok(Some(unit))
    }

    // Training and staging must agree on both eligibility and linker order.
    pub fn native_source(&self, file: &str) -> Result<Option<String>> {
        if !file.starts_with("vendor/")
            && !file.ends_with(".blade.php")
            && (file.ends_with(".php") || file == self.entry)
        {
            let bytes = fs::read(self.root.join(file))?;
            if bytes.starts_with(b"<?php") && bytes.windows(12).any(|s| s == b"strict_types") {
                return Ok(Some(String::from_utf8(bytes)?));
            }
        }
        Ok(None)
    }

    pub fn stage(
        &self,
        out: &Path,
        target: backend::Target,
        laravel: crate::laravel::Mode,
    ) -> Result<String> {
        self.stage_with_profile(out, target, laravel, None)
    }

    fn stage_with_profile(
        &self,
        out: &Path,
        target: backend::Target,
        laravel: crate::laravel::Mode,
        profile: Option<&Path>,
    ) -> Result<String> {
        for warning in &self.warnings {
            eprintln!("phpc: {warning}");
        }
        let app = out.join("app");
        fs::create_dir(&app)?;
        let mut sources = Vec::new();
        let mut actions = crate::laravel::Actions::default();
        for file in &self.files {
            let from = self.root.join(file);
            let dest = app.join(file);
            fs::create_dir_all(dest.parent().unwrap())?;
            if let Some(source) = self.native_source(file)? {
                let unit = frontend::parse(source)?;
                if matches!(laravel, crate::laravel::Mode::Http { actions: true, .. }) {
                    unit.inspect(|namespace, tokens| actions.collect(namespace, tokens));
                }
                sources.push((file.as_str(), dest, unit));
            } else if let Some(unit) = self.vendor_unit(file)? {
                sources.push((file.as_str(), dest, unit));
            } else {
                fs::copy(from, dest)?;
            }
        }
        if let Some(path) = profile {
            crate::profile::request_composer(path, self, sources.iter().map(|(name, _, _)| *name))?;
        }
        let merged = backend::link_units(sources, true)?;
        laravel.specialize(&app, &merged.helper_namespace, &actions)?;
        backend::build_module(&merged, out, target, laravel)?;
        println!(
            "{} packages, {} files, {} native functions",
            self.packages.len(),
            self.files.len(),
            merged.native.len()
        );
        Ok(merged.helper_namespace)
    }
}

#[test]
#[cfg(any(target_os = "macos", target_os = "linux"))]
fn static_priorities_follow_declarations_and_stop_speculating_after_two_hops() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fs::create_dir_all(root.join("vendor/composer")).unwrap();
    fs::create_dir(root.join("src")).unwrap();
    fs::write(
        root.join("composer.json"),
        r#"{"autoload":{"psr-4":{"Demo\\":"src/"},"files":["boot.php"]}}"#,
    )
    .unwrap();
    for name in ["autoload_static", "autoload_real", "ClassLoader"] {
        fs::write(root.join(format!("vendor/composer/{name}.php")), "<?php").unwrap();
    }
    fs::write(root.join("vendor/autoload.php"), "<?php").unwrap();
    fs::write(root.join("boot.php"), "<?php throw new Exception;").unwrap();
    fs::write(
        root.join("main.php"),
        r"<?php namespace Demo {
        require __DIR__.'/vendor/autoload.php';
        new One(); new Both();
        require __DIR__.'/src/Both.php';
        new $dynamic();
    }",
    )
    .unwrap();
    for (name, body) in [
        (
            "One",
            r"namespace Demo { use Demo\Helper as H; class One implements I, J { use H, Other; function run(){ new Two(); } } }",
        ),
        ("I", "namespace Demo; interface I {}"),
        ("J", "namespace Demo; interface J {}"),
        ("Helper", "namespace Demo; trait Helper {}"),
        ("Other", "namespace Demo; trait Other {}"),
        (
            "Two",
            "namespace Demo; class Two { function nested(){ new Three(); new One(); } }",
        ),
        ("Three", "namespace Demo; class Three {}"),
        (
            "Both",
            "namespace Demo; require_once dirname(__DIR__).'/main.php'; class Both {}",
        ),
        ("Dynamic", "namespace Demo; class Dynamic {}"),
    ] {
        fs::write(
            root.join(format!("src/{name}.php")),
            format!("<?php {body}"),
        )
        .unwrap();
    }
    let entry = root.join("main.php");
    let plain = discover_web(&entry, &Default::default()).unwrap();
    let budget = discover_for_budget(&entry, true, &Default::default()).unwrap();
    assert_eq!(
        serde_json::to_value(plain).unwrap(),
        serde_json::to_value(&budget).unwrap()
    );
    let weights = budget.priorities;
    for name in [
        "main.php",
        "boot.php",
        "vendor/autoload.php",
        "src/Both.php",
    ] {
        assert_eq!(weights[name], 64);
    }
    for name in ["One", "I", "J", "Helper", "Other"] {
        assert_eq!(weights[&format!("src/{name}.php")], 16);
    }
    assert_eq!(weights["src/Two.php"], 4);
    assert!(!weights.contains_key("src/Three.php"));
    assert!(!weights.contains_key("src/Dynamic.php"));
    // The full diagnostic remains unbounded by the storage heuristic.
    let report = reachability(&entry, &Default::default())
        .unwrap()
        .reachability
        .unwrap();
    assert!(
        report["reached"]
            .as_array()
            .unwrap()
            .iter()
            .any(|v| v == "src/Three.php")
    );
}

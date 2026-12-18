// Composer applications need a physical tree for autoloading, stat, directory
// scans and views. Keep this mode separate from explicit bytecode bundles.
use crate::{Result, backend, frontend};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::process::Command;

#[derive(Serialize, Deserialize)]
pub struct Project {
    pub entry: String,
    pub packages: Vec<String>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub native_packages: BTreeSet<String>,
    pub files: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    reachability: Option<serde_json::Value>,
    pub warnings: Vec<String>,
    #[serde(skip_serializing)]
    pub extensions: std::collections::BTreeMap<String, Vec<String>>,
    #[serde(skip_serializing)]
    pub required_code: std::collections::BTreeSet<String>,
    #[cfg(any(target_os = "macos", target_os = "linux"))]
    #[serde(skip_serializing)]
    pub vendor_classes: Vec<String>,
    #[serde(skip)]
    pub root: PathBuf,
}

pub fn discover(entry: &Path) -> Result<Project> {
    discover_with(entry, &Default::default())
}

pub fn discover_with(entry: &Path, extensions: &crate::extensions::Selection) -> Result<Project> {
    inspect(entry, extensions, "default")
}

#[cfg(any(target_os = "macos", target_os = "linux"))]
pub fn discover_web(entry: &Path) -> Result<Project> {
    inspect(entry, &Default::default(), "web")
}

pub fn reachability(entry: &Path, extensions: &crate::extensions::Selection) -> Result<Project> {
    inspect(entry, extensions, "reachability")
}

fn inspect(entry: &Path, extensions: &crate::extensions::Selection, mode: &str) -> Result<Project> {
    let entry = entry
        .canonicalize()
        .map_err(|e| format!("cannot read {}: {e}", entry.display()))?;
    let root = entry
        .ancestors()
        .skip(1)
        .find(|dir| dir.join("composer.json").is_file())
        .ok_or("no composer.json above entry")?;
    let script = include_str!("discover.php").strip_prefix("<?php").unwrap();
    let combined;
    let script = if mode == "reachability" {
        let analysis = include_str!("reachability.php")
            .strip_prefix("<?php")
            .unwrap();
        combined = format!("{script}\n{analysis}");
        &combined
    } else {
        script
    };
    let mut php = Command::new("php");
    php.arg("-n");
    extensions.configure(&mut php);
    let result = php
        .current_dir(root)
        .args(["-d", "display_errors=stderr", "-r", script, "--"])
        .arg(entry.strip_prefix(root)?)
        .arg(mode)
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

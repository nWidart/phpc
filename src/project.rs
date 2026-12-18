// Composer applications need a physical tree for autoloading, stat, directory
// scans and views. Keep this mode separate from explicit bytecode bundles.
use crate::ir::{Body, Program};
use crate::{Result, backend, frontend};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::process::Command;

#[derive(Serialize, Deserialize)]
pub struct Project {
    pub entry: String,
    pub packages: Vec<String>,
    pub files: Vec<String>,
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
    let entry = entry.canonicalize()?;
    let root = entry
        .ancestors()
        .skip(1)
        .find(|dir| dir.join("composer.json").is_file())
        .ok_or("no composer.json above entry")?;
    let script = include_str!("discover.php").strip_prefix("<?php").unwrap();
    let mut php = Command::new("php");
    php.arg("-n");
    extensions.configure(&mut php);
    let result = php
        .current_dir(root)
        .args(["-d", "display_errors=stderr", "-r", script, "--"])
        .arg(entry.strip_prefix(root)?)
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
    fs::create_dir(out)?;
    project
        .stage(out, backend::Target::Reusable, laravel)
        .map(|_| ())
}

impl Project {
    pub fn stage(
        &self,
        out: &Path,
        target: backend::Target,
        laravel: crate::laravel::Mode,
    ) -> Result<String> {
        for warning in &self.warnings {
            eprintln!("phpc: {warning}");
        }
        let app = out.join("app");
        fs::create_dir(&app)?;
        let mut sources = Vec::new();
        let mut actions = crate::laravel::Actions::default();
        let mut digest = Sha256::new();
        for file in &self.files {
            let from = self.root.join(file);
            let dest = app.join(file);
            fs::create_dir_all(dest.parent().unwrap())?;
            if !file.starts_with("vendor/")
                && !file.ends_with(".blade.php")
                && (file.ends_with(".php") || file == &self.entry)
            {
                let bytes = fs::read(&from)?;
                if bytes.starts_with(b"<?php") && bytes.windows(12).any(|s| s == b"strict_types") {
                    let program =
                        frontend::compile_with(String::from_utf8(bytes)?, |namespace, tokens| {
                            if matches!(laravel, crate::laravel::Mode::Http { actions: true, .. }) {
                                actions.collect(namespace, tokens);
                            }
                        })?;
                    digest.update(program.helper_namespace.as_bytes());
                    if !program.native.is_empty() {
                        sources.push((file, dest, program));
                        continue;
                    }
                    fs::write(dest, program.source)?;
                    continue;
                }
            }
            fs::copy(from, dest)?;
        }
        // One extension for the whole application. Each file retains its
        // original source offsets and only calls functions proven in that file.
        let mut merged = Program {
            source: String::new(),
            has_payload: false,
            helper_namespace: format!("Phpc_{:x}", digest.finalize()),
            native: Vec::new(),
        };
        for (file, dest, mut program) in sources {
            let offset = merged.native.len();
            program
                .helper_namespace
                .clone_from(&merged.helper_namespace);
            fs::write(dest, backend::rewrite(&program, offset))?;
            for mut kernel in program.native {
                match &mut kernel.body {
                    Body::Json(plan) => plan.consumer += offset,
                    Body::JsonResponse { decoder, .. } => *decoder += offset,
                    Body::Integer(_) => {}
                }
                println!(
                    "phpc_native_{} {} ({}:{})",
                    merged.native.len(),
                    kernel.name,
                    file,
                    kernel.line
                );
                merged.native.push(kernel);
            }
        }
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

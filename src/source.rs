// Plan the strict build from the same discovery inventory used by the packer.
// Do not evaluate the Composer loader, bootstrap, config, or application.
use crate::{Result, project::Project};
use serde::{Deserialize, Serialize};
use std::{collections::BTreeSet, fs, io::Write, path::Path, process::Command};

// Template engines are trusted build tools. Never execute one during audit
// or packaging. Pin both the original and the PHP emitted by the engine.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Template {
    path: String,
    source_sha256: String,
    compiled_sha256: String,
}

impl Template {
    fn prepare(&self, root: &Path, artifacts: &Path, scratch: &Path) -> Result<()> {
        let path = &self.path;
        if ![".blade.php", ".tpl", ".twig"]
            .iter()
            .any(|suffix| path.ends_with(suffix))
        {
            return Err(format!("unsupported template path: {path}").into());
        }
        if crate::digest(&fs::read(root.join(path))?) != self.source_sha256 {
            return Err(format!("stale template source: {path}").into());
        }
        let hash = &self.compiled_sha256;
        if hash.len() != 64 || !hash.bytes().all(|c| c.is_ascii_hexdigit()) {
            return Err(format!("invalid compiled template digest: {path}").into());
        }
        let input = artifacts.join(format!("{hash}.php"));
        if !fs::symlink_metadata(&input).is_ok_and(|f| f.is_file()) {
            return Err(format!(
                "missing or non-regular template artifact for {path}: {}",
                input.display()
            )
            .into());
        }
        let bytes = fs::read(input)?;
        if crate::digest(&bytes) != *hash {
            return Err(format!("compiled template digest mismatch: {path}").into());
        }
        // Keep the verified bytes private until Zend compiles them. Neither
        // audit nor the standalone compiler modifies the installed project.
        let dest = scratch.join(path);
        fs::create_dir_all(dest.parent().unwrap())?;
        fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(dest)?
            .write_all(&bytes)?;
        Ok(())
    }
}

#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields, default)]
struct Policy {
    include: Vec<String>,
    exclude: Vec<String>,
    modules: Vec<String>,
    templates: Vec<Template>,
}

impl Policy {
    fn parse(path: Option<&Path>) -> Result<Self> {
        let Some(path) = path else {
            return Ok(Self::default());
        };
        let bytes = std::fs::read(path)?;
        // Serde also accepts positional arrays for structs. Require named fields.
        if !bytes.trim_ascii_start().starts_with(b"{") {
            return Err("resource policy must be a JSON object".into());
        }
        Ok(serde_json::from_slice(&bytes)?)
    }

    fn read(path: Option<&Path>, project: &Project) -> Result<Self> {
        let mut policy = Self::parse(path)?;
        // Discovery has already validated and added the include list. A
        // different list means the policy changed or bypassed discovery.
        let mut include = policy.include.clone();
        include.sort();
        if include != project.included {
            return Err("resource policy include paths must be applied during Composer discovery; this command does not support include".into());
        }
        for name in &policy.include {
            if policy.exclude.contains(name) {
                return Err(format!("resource policy both includes and excludes {name}").into());
            }
        }
        let mut seen = BTreeSet::new();
        for name in policy
            .exclude
            .iter()
            .chain(&policy.modules)
            .chain(policy.templates.iter().map(|t| &t.path))
        {
            if !seen.insert(name) {
                return Err(format!("duplicate resource policy path: {name}").into());
            }
            if name.contains(['*', '?', '[', ']']) || project.files.binary_search(name).is_err() {
                return Err(
                    format!("resource policy requires a discovered literal path: {name}").into(),
                );
            }
        }
        for name in &policy.exclude {
            if project.required_code.contains(name)
                || !(name.ends_with(".md") || name.ends_with(".stub"))
            {
                return Err(format!(
                    "only .md and .stub resources outside known code dependencies may be excluded: {name}"
                )
                .into());
            }
        }
        for name in &policy.modules {
            if Path::new(name).extension().is_some() {
                return Err(format!(
                    "only extensionless PHP scripts may be added as modules: {name}"
                )
                .into());
            }
        }
        policy.templates.sort_by(|a, b| a.path.cmp(&b.path));
        policy.include = include;
        policy.modules.sort();
        policy.exclude.sort();
        Ok(policy)
    }
}

// Read only the explicit additions, before discovery. The full policy is
// checked again against the resulting inventory.
pub fn policy_include(path: Option<&Path>) -> Result<crate::project::Additions> {
    let policy = Policy::parse(path)?;
    Ok(crate::project::Additions {
        include: policy.include,
        modules: policy.modules,
    })
}

#[derive(Serialize)]
pub struct Plan {
    pub included: Vec<String>,
    pub modules: Vec<String>,
    pub resources: Vec<String>,
    pub templates: Vec<String>,
    #[serde(skip)]
    prepared: Option<tempfile::TempDir>,
    pub excluded: Vec<String>,
    pub blocked: std::collections::BTreeMap<String, String>,
}

#[cfg(any(target_os = "macos", target_os = "linux"))]
impl Plan {
    pub fn install_templates(&self, staging: &Path) -> Result<()> {
        if let Some(prepared) = &self.prepared {
            for name in &self.templates {
                fs::copy(prepared.path().join(name), staging.join(name))?;
            }
        }
        Ok(())
    }
}

pub fn audit(entry: &Path, policy: Option<&Path>) -> Result<()> {
    let include = policy_include(policy)?;
    let project = crate::project::discover_with(entry, &Default::default(), &include)?;
    let report = plan(&project, &project.root, policy)?;
    println!(
        "{}",
        serde_json::to_string_pretty(&serde_json::json!({
            "entry": project.entry, "warnings": project.warnings, "plan": report
        }))?
    );
    Ok(())
}

pub fn plan(project: &Project, root: &Path, policy_path: Option<&Path>) -> Result<Plan> {
    let policy = Policy::read(policy_path, project)?;
    let prepared = if policy.templates.is_empty() {
        None
    } else {
        let location = policy_path
            .ok_or("missing template policy")?
            .canonicalize()?;
        if location.starts_with(&project.root) {
            return Err("keep template policies and artifacts outside the application tree".into());
        }
        let artifacts = location
            .parent()
            .ok_or("missing template artifact directory")?;
        let scratch = tempfile::tempdir()?;
        for template in &policy.templates {
            if template.path == project.entry {
                return Err(
                    format!("entry cannot be replaced by a template: {}", template.path).into(),
                );
            }
            template.prepare(root, artifacts, scratch.path())?;
        }
        Some(scratch)
    };
    let mut plan = Plan {
        included: policy.include,
        modules: Vec::new(),
        resources: Vec::new(),
        templates: policy.templates.into_iter().map(|t| t.path).collect(),
        prepared,
        excluded: policy.exclude,
        blocked: Default::default(),
    };
    let inspect = [crate::vm::HALT_PROOF, include_str!("source.php")]
        .map(|php| php.strip_prefix("<?php").unwrap())
        .concat();
    let selected: Vec<_> = project
        .files
        .iter()
        .filter(|name| plan.excluded.binary_search(name).is_err())
        .collect();
    for batch in selected.chunks(128) {
        let flags: String = batch
            .iter()
            .map(|name| {
                if plan.templates.binary_search(name).is_ok() {
                    '2'
                } else if policy.modules.binary_search(name).is_ok() {
                    '1'
                } else {
                    '0'
                }
            })
            .collect();
        let output = Command::new("php")
            .current_dir(root)
            .args([
                "-n",
                "-d",
                "display_errors=stderr",
                "-r",
                &inspect,
                "--",
                &project.entry,
                &flags,
            ])
            .arg(
                plan.prepared
                    .as_ref()
                    .map(|d| d.path())
                    .unwrap_or(Path::new("")),
            )
            .args(batch)
            .output()?;
        if !output.status.success() || !output.stderr.is_empty() {
            return Err(format!(
                "PHP source audit failed: {}",
                String::from_utf8_lossy(&output.stderr)
            )
            .into());
        }
        let kinds: Vec<String> = serde_json::from_slice(&output.stdout)?;
        if kinds.len() != batch.len() {
            return Err("incomplete source audit".into());
        }
        for (&file, kind) in batch.iter().zip(kinds) {
            match kind.as_str() {
                "module" => plan.modules.push(file.clone()),
                "resource" => plan.resources.push(file.clone()),
                _ => {
                    plan.blocked.insert(file.clone(), kind);
                }
            }
        }
    }
    Ok(plan)
}

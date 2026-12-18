// Plan the strict build from the same discovery inventory used by the packer.
// Do not evaluate the Composer loader, bootstrap, config, or application.
use crate::{Result, project::Project};
use serde::{Deserialize, Serialize};
use std::{collections::BTreeSet, path::Path, process::Command};

#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields, default)]
struct Policy {
    exclude: Vec<String>,
    modules: Vec<String>,
}

impl Policy {
    fn read(path: Option<&Path>, project: &Project) -> Result<Self> {
        let Some(path) = path else {
            return Ok(Self::default());
        };
        let bytes = std::fs::read(path)?;
        // Serde also accepts positional arrays for structs. Require named fields.
        if !bytes.trim_ascii_start().starts_with(b"{") {
            return Err("resource policy must be a JSON object".into());
        }
        let mut policy: Self = serde_json::from_slice(&bytes)?;
        let mut seen = BTreeSet::new();
        for name in policy.exclude.iter().chain(&policy.modules) {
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
        policy.modules.sort();
        policy.exclude.sort();
        Ok(policy)
    }
}

#[derive(Serialize)]
pub struct Plan {
    pub modules: Vec<String>,
    pub resources: Vec<String>,
    pub excluded: Vec<String>,
    pub blocked: std::collections::BTreeMap<String, String>,
}

pub fn audit(entry: &Path, policy: Option<&Path>) -> Result<()> {
    let project = crate::project::discover(entry)?;
    let report = plan(&project, &project.root, policy)?;
    println!(
        "{}",
        serde_json::to_string_pretty(&serde_json::json!({
            "entry": project.entry, "warnings": project.warnings, "plan": report
        }))?
    );
    Ok(())
}

pub fn plan(project: &Project, root: &Path, policy: Option<&Path>) -> Result<Plan> {
    let policy = Policy::read(policy, project)?;
    let mut plan = Plan {
        modules: Vec::new(),
        resources: Vec::new(),
        excluded: policy.exclude,
        blocked: Default::default(),
    };
    let inspect = include_str!("source.php").strip_prefix("<?php").unwrap();
    let selected: Vec<_> = project
        .files
        .iter()
        .filter(|name| plan.excluded.binary_search(name).is_err())
        .collect();
    for batch in selected.chunks(128) {
        let flags: String = batch
            .iter()
            .map(|name| {
                if policy.modules.binary_search(name).is_ok() {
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
                inspect,
                "--",
                &project.entry,
                &flags,
            ])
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

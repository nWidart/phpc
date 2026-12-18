// Plan the strict build from the same discovery inventory used by the packer.
// Do not evaluate the Composer loader, bootstrap, config, or application.
use crate::{Result, project::Project};
use serde::Serialize;
use std::{path::Path, process::Command};

#[derive(Serialize)]
pub struct Plan {
    pub modules: Vec<String>,
    pub resources: Vec<String>,
    pub blocked: std::collections::BTreeMap<String, String>,
}

pub fn audit(entry: &Path) -> Result<()> {
    let project = crate::project::discover(entry)?;
    let report = plan(&project, &project.root)?;
    println!(
        "{}",
        serde_json::to_string_pretty(&serde_json::json!({
            "entry": project.entry, "warnings": project.warnings, "plan": report
        }))?
    );
    Ok(())
}

pub fn plan(project: &Project, root: &Path) -> Result<Plan> {
    let mut plan = Plan {
        modules: Vec::new(),
        resources: Vec::new(),
        blocked: Default::default(),
    };
    let inspect = include_str!("source.php").strip_prefix("<?php").unwrap();
    for batch in project.files.chunks(128) {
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
        for (file, kind) in batch.iter().zip(kinds) {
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

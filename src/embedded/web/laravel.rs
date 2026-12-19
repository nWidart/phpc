// Laravel preparation is opt-in. The passive path never includes a project file.
mod vite;

use super::Assets;
use crate::{
    Result,
    project::{self, Project},
    source,
};
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::path::Path;
use std::process::Command;

const BOOT: &str = "bootstrap/app.php";
const ORIGINAL: &str = "bootstrap/phpc-app.php";
const VIEWS: &str = "bootstrap/phpc-views.php";

struct Inventory {
    plan: source::Plan,
    blade: BTreeMap<String, String>,
    assets: Assets,
    resources: Vec<String>,
}

fn inspect(project: &Project, root: &Path, policy: Option<&Path>) -> Result<Inventory> {
    // The entry is public/index.php or another front controller beside it,
    // such as a persistent worker entry. Assets are served from public/.
    let front = project
        .entry
        .strip_prefix("public/")
        .and_then(|name| name.strip_suffix(".php"))
        .is_some_and(|stem| !stem.is_empty() && !stem.contains('/'));
    if !front
        || !project.files.iter().any(|f| f == BOOT)
        || !project.packages.iter().any(|p| p == "laravel/framework")
    {
        return Err(
            "expected an installed Laravel application with a front controller in public/ and bootstrap/app.php"
                .into(),
        );
    }
    // Apply only reviewed literal names present in this installation. The
    // normal policy reader still checks known includes, eager files and maps.
    let default = root.join("reviewed.json");
    if policy.is_none() {
        let mut reviewed: BTreeMap<String, Vec<String>> =
            serde_json::from_str(include_str!("../../../examples/templates/http.json"))?;
        for paths in reviewed.values_mut() {
            paths.retain(|name| project.files.binary_search(name).is_ok());
        }
        fs::write(&default, serde_json::to_vec(&reviewed)?)?;
    }
    let mut plan = source::plan(project, &project.root, Some(policy.unwrap_or(&default)))?;
    if !plan.templates.is_empty() || !plan.included.is_empty() {
        return Err(
            "Laravel prepares its own templates. Use only modules and exclude in the policy".into(),
        );
    }
    let mut blade = BTreeMap::new();
    plan.blocked.retain(|name, why| {
        if name.ends_with(".blade.php") && why == "Blade template requires precompilation" {
            blade.insert(name.clone(), why.clone());
            false
        } else {
            true
        }
    });
    for name in [ORIGINAL, VIEWS] {
        if project.files.iter().any(|f| f.eq_ignore_ascii_case(name)) {
            plan.blocked
                .insert(name.into(), "reserved Laravel bootstrap module".into());
        }
    }
    let mut resources = Vec::new();
    let assets = Assets::collect(
        &project.root.join("public"),
        root,
        "public/",
        project.files.iter(),
        &mut resources,
    )?;
    let mut inventory = Inventory {
        plan,
        blade,
        assets,
        resources,
    };
    vite::check(project, root, &mut inventory)?;
    Ok(inventory)
}

pub(in crate::embedded) fn preflight(
    project: &Project,
    root: &Path,
    policy: Option<&Path>,
) -> Result<source::Plan> {
    Ok(inspect(project, root, policy)?.plan)
}

pub fn audit(args: &[OsString]) -> Result<()> {
    let (entry, policy) = match args {
        [entry] => (entry, None),
        [flag, file, entry] if flag == "--policy" => (entry, Some(Path::new(file))),
        _ => return Err("expected phpc audit --laravel [--policy FILE] public/index.php".into()),
    };
    let include = source::policy_include(policy)?;
    let project = project::discover_web(entry.as_ref(), &include)?;
    let scratch = tempfile::tempdir()?;
    let inventory = inspect(&project, scratch.path(), policy)?;
    println!(
        "{}",
        serde_json::to_string_pretty(&serde_json::json!({
            "entry": project.entry, "warnings": project.warnings, "plan": inventory.plan,
            "blade": inventory.blade.keys().collect::<Vec<_>>(), "private_assets": inventory.resources
        }))?
    );
    Ok(())
}

pub(in crate::embedded) fn prepare(
    project: &mut Project,
    root: &Path,
    policy: Option<&Path>,
) -> Result<(source::Plan, Assets)> {
    let mut inventory = inspect(project, root, policy)?;
    let blockers = inventory
        .plan
        .blocked
        .iter()
        .map(|(name, reason)| format!("{name}: {reason}"))
        .collect::<Vec<_>>();
    if !blockers.is_empty() {
        return Err(format!("cannot prepare Laravel:\n{}", blockers.join("\n")).into());
    }

    // Boot a disposable copy of the inputs, without the native rewrites in
    // app/, the caller's environment, .env, storage or cached configuration.
    let copy = root.join("trusted");
    let staged = root.join("app");
    for (from, files) in [
        (&project.root, &project.files),
        (&staged, &inventory.resources),
    ] {
        for name in files {
            let dest = copy.join(name);
            fs::create_dir_all(dest.parent().unwrap())?;
            fs::copy(from.join(name), dest)?;
        }
    }
    for path in [
        "bootstrap/cache",
        "storage/framework/views",
        "storage/framework/sessions",
        "storage/framework/cache/data",
        "storage/logs",
    ] {
        fs::create_dir_all(copy.join(path))?;
    }
    // The existing preparation helper consumes only unresolved templates.
    inventory.plan.blocked = inventory.blade;
    let audit = serde_json::json!({"entry": project.entry, "plan": inventory.plan});
    fs::write(root.join("audit.json"), serde_json::to_vec(&audit)?)?;
    fs::write(
        root.join("prepare.php"),
        include_str!("../../../examples/templates/prepare.php"),
    )?;
    fs::write(
        root.join("blade.php"),
        include_str!("../../../examples/templates/blade.php"),
    )?;
    let generated = root.join("generated");
    let status = Command::new("php")
        .current_dir(&copy)
        .env_clear()
        .env("PATH", std::env::var_os("PATH").unwrap_or_default())
        .args(["-n", "-d", "display_errors=stderr"])
        .arg(root.join("prepare.php"))
        .arg(&copy)
        .arg(root.join("audit.json"))
        .arg(root.join("blade.php"))
        .arg(&generated)
        .status()?;
    if !status.success() {
        return Err("trusted Laravel Blade preparation failed".into());
    }

    // Wrap only the staged bootstrap. The application's own front controller
    // still requires bootstrap/app.php and handles the request normally.
    fs::rename(staged.join(BOOT), staged.join(ORIGINAL))?;
    fs::write(staged.join(BOOT), include_str!("laravel-bootstrap.php"))?;
    fs::write(
        staged.join(VIEWS),
        include_str!("../../../examples/frameworks/laravel/bootstrap/compiled-views.php"),
    )?;
    project
        .files
        .extend([ORIGINAL.to_owned(), VIEWS.to_owned()]);
    project.files.sort();
    let mut plan =
        crate::packaging::strict_plan(project, root, Some(&generated.join("policy.json")))?;
    plan.resources.extend(inventory.resources);
    Ok((plan, inventory.assets))
}

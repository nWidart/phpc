use super::{App, web};
use crate::{Result, embedded::extensions, project::Project, source};
use std::env;
use std::fs;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};

fn state(app: &App) -> Result<()> {
    if env::var_os("APP_KEY").is_none_or(|key| key.is_empty()) {
        return Err("export the existing Laravel APP_KEY at runtime. phpc never reads .env or generates keys".into());
    }
    let remedy = "set PHPC_STATE_DIR to a private, writable absolute directory outside the project";
    let path = env::var_os("PHPC_STATE_DIR")
        .map(PathBuf::from)
        .ok_or(remedy)?;
    if !path.is_absolute() || path.is_symlink() || path.file_name().is_none() {
        return Err(remedy.into());
    }
    let parent = path.parent().unwrap().canonicalize().map_err(|_| remedy)?;
    if parent
        .join(path.file_name().unwrap())
        .starts_with(&app.root)
    {
        return Err(remedy.into());
    }
    let dir = if path.exists() {
        let meta = fs::symlink_metadata(&path)?;
        if !meta.is_dir() || meta.uid() != unsafe { libc::geteuid() } || meta.mode() & 0o022 != 0 {
            return Err(remedy.into());
        }
        path
    } else {
        parent
    };
    tempfile::tempfile_in(dir).map_err(|_| remedy)?;
    Ok(())
}

pub(super) fn check(app: &App, project: &Project, sdk: &Path) -> Result<()> {
    let laravel = project.packages.iter().any(|p| p == "laravel/framework");
    if laravel && !app.options.trust {
        return Err("review phpc audit --laravel public/index.php, then run phpc serve --trust-laravel only if you trust the app and providers to execute during Blade preparation".into());
    }
    let mut requirements = project.extensions.clone();
    if app.options.trust {
        if !laravel || project.entry != "public/index.php" || app.public != app.root.join("public")
        {
            return Err("--trust-laravel requires an installed Laravel app with public/index.php and --public-root public".into());
        }
        state(app)?;
        let driver = match env::var("DB_CONNECTION").as_deref() {
            Ok("mysql" | "mariadb") => Some("pdo_mysql"),
            Ok("sqlite") => Some("pdo_sqlite"),
            Ok("pgsql") => Some("pdo_pgsql"),
            Ok("sqlsrv") => Some("pdo_sqlsrv"),
            _ => None,
        };
        if let Some(driver) = driver {
            requirements
                .entry(driver.into())
                .or_default()
                .push("DB_CONNECTION".into());
        }
    }
    if project
        .warnings
        .iter()
        .any(|s| s.contains("unresolved autoload mapping"))
        || [
            "autoload_classmap.php",
            "autoload_psr4.php",
            "autoload_namespaces.php",
        ]
        .iter()
        .any(|file| !app.root.join("vendor/composer").join(file).is_file())
    {
        return Err("missing or unsupported Composer maps. Run composer dump-autoload -o --no-plugins --no-scripts in a separate clean checkout".into());
    }
    for warning in &project.warnings {
        eprintln!("phpc: {warning}");
    }
    extensions::select(sdk, &app.root, &[], &requirements, &[], false)
        .map_err(|e| format!("{e}. Use a phpc SDK with the required extensions"))?;
    Ok(())
}

pub(super) fn audit(app: &App, project: &Project, sdk: &Path) -> Result<()> {
    let policy = app.options.policy.as_deref();
    let scratch = tempfile::tempdir()?;
    let plan = if app.options.trust {
        web::laravel::preflight(project, scratch.path(), policy)
            .map_err(|e| format!("{e}. Check phpc audit --laravel public/index.php and run npm run build for missing frontend assets"))?
    } else {
        source::plan(project, &app.root, policy)?
    };
    if let Some((name, reason)) = plan.blocked.first_key_value() {
        return Err(format!("{name}: {reason}. Review phpc audit and prepare templates with --policy, or run npm run build for missing Vite assets").into());
    }
    let files = plan
        .modules
        .iter()
        .map(|name| app.root.join(name))
        .collect::<Vec<_>>();
    extensions::select(sdk, scratch.path(), &files, &project.extensions, &[], false)
        .map_err(|e| format!("{e}. Use a phpc SDK with the required extensions and PDO drivers"))?;
    Ok(())
}

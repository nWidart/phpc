//! Explicit ordinary PHP modules. OPcache is a separate Zend extension.
use crate::{Result, launch};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

// A fixed order also puts PDO before its drivers. Never turn arbitrary input
// (including bundle metadata) into a path or a PHP configuration directive.
const SUPPORTED: &[&str] = &[
    "pdo",
    "pdo_sqlite",
    "sqlite3",
    "mbstring",
    "openssl",
    "curl",
    "intl",
    "bcmath",
    "calendar",
];

fn names(list: &str) -> Result<Vec<String>> {
    let mut requested = Vec::new();
    for token in list.split(',') {
        let name = token.to_ascii_lowercase();
        if !SUPPORTED.contains(&name.as_str()) || requested.contains(&name) {
            return Err(format!("unknown or duplicate PHP extension: {token:?}").into());
        }
        requested.push(name);
    }
    Ok(SUPPORTED
        .iter()
        .filter(|&&name| {
            requested
                .iter()
                .any(|n| n == name || (name == "pdo" && n == "pdo_sqlite"))
        })
        .map(|&s| s.to_owned())
        .collect())
}

#[derive(Deserialize)]
struct Host {
    version: String,
    binary: PathBuf,
    directory: PathBuf,
    builtins: Vec<String>,
}

fn php() -> Command {
    let mut cmd = Command::new("php");
    cmd.args(["-n", "-d", "display_errors=stderr"]);
    cmd
}

fn capture(cmd: &mut Command) -> Result<Vec<u8>> {
    let result = cmd.output()?;
    // A module API mismatch is usually a warning with exit status zero.
    if !result.status.success() || !result.stderr.is_empty() {
        return Err(format!(
            "PHP extension probe failed ({}): {}",
            result.status,
            String::from_utf8_lossy(&result.stderr).trim()
        )
        .into());
    }
    Ok(result.stdout)
}

impl Host {
    fn inspect(directory: Option<PathBuf>) -> Result<Self> {
        let mut host: Self = serde_json::from_slice(&capture(php().args(["-r", r#"
echo json_encode(['version'=>PHP_VERSION, 'binary'=>PHP_BINARY,
    'directory'=>ini_get('extension_dir'), 'builtins'=>array_map('strtolower',get_loaded_extensions())],
    JSON_THROW_ON_ERROR);"#]))?)?;
        if let Some(dir) = directory {
            host.directory = dir.canonicalize()?;
        }
        Ok(host)
    }

    fn shared(&self, required: &[String]) -> Vec<String> {
        required
            .iter()
            .filter(|name| !self.builtins.contains(name))
            .cloned()
            .collect()
    }
}

pub fn probe(php: &Path, dir: &Path, shared: &[String], required: &[String]) -> Result<()> {
    if required.is_empty() {
        return Ok(());
    }
    if !shared.is_empty()
        && !dir
            .as_os_str()
            .as_encoded_bytes()
            .iter()
            .all(|b| b.is_ascii_alphanumeric() || b"/_-. @".contains(b))
    {
        return Err(format!("unsafe PHP extension directory: {}", dir.display()).into());
    }
    let mut cmd = Command::new(php);
    cmd.args(["-n", "-d", "display_errors=stderr"]);
    launch::extensions(&mut cmd, dir, shared);
    let output = capture(
        cmd.args([
            "-r",
            r#"
foreach (array_slice($argv,1) as $name) {
    if (!extension_loaded($name)) throw new Error("required extension unavailable: $name");
}
echo 'ok';"#,
            "--",
        ])
        .args(required),
    )?;
    if output != b"ok" {
        return Err("unexpected output from PHP extension probe".into());
    }
    Ok(())
}

pub fn report(directory: Option<PathBuf>) -> Result<()> {
    let host = Host::inspect(directory)?;
    let mut modules = BTreeMap::new();
    for &name in SUPPORTED {
        let file = host.directory.join(format!("{name}.so"));
        let required = names(name)?;
        let shared = host.shared(&required);
        let info = if host.builtins.iter().any(|n| n == name) {
            serde_json::json!({"kind":"built-in"})
        } else if !file.is_file() {
            serde_json::json!({"kind":"missing"})
        } else if let Err(error) = probe(&host.binary, &host.directory, &shared, &required) {
            serde_json::json!({"kind":"incompatible","path":file,"error":error.to_string()})
        } else {
            serde_json::json!({"kind":"shared","path":file})
        };
        modules.insert(name, info);
    }
    println!(
        "{}",
        serde_json::to_string_pretty(&serde_json::json!({
            "php":host.binary,"version":host.version,"extension_dir":host.directory,"modules":modules
        }))?
    );
    Ok(())
}

#[derive(Default)]
pub struct Selection {
    pub required: Vec<String>,
    pub shared: Vec<String>,
    pub directory: PathBuf,
}

impl Selection {
    pub fn parse(args: &mut Vec<OsString>) -> Result<Self> {
        if args.get(1).is_none_or(|s| s != "--extensions")
            || !matches!(
                args[0].to_str(),
                Some("run" | "pack" | "standalone" | "discover")
            )
        {
            return Ok(Self::default());
        }
        let required = names(
            args.get(2)
                .and_then(|s| s.to_str())
                .ok_or("expected --extensions name[,name...]")?,
        )?;
        args.drain(1..3);
        let directory = if args.get(1).is_some_and(|s| s == "--extension-dir") {
            if args.len() < 3 {
                return Err("expected --extension-dir directory".into());
            }
            args.remove(1);
            Some(PathBuf::from(args.remove(1)))
        } else {
            None
        };
        let host = Host::inspect(directory)?;
        let shared = host.shared(&required);
        for name in &shared {
            let file = host.directory.join(format!("{name}.so"));
            if !file.is_file() {
                return Err(format!("missing PHP extension {name}: {}", file.display()).into());
            }
        }
        probe(&host.binary, &host.directory, &shared, &required)?;
        if matches!(args[0].to_str(), Some("standalone" | "pack")) {
            let config = Command::new("php-config").arg("--version").output()?;
            if !config.status.success()
                || String::from_utf8_lossy(&config.stdout).trim() != host.version
            {
                return Err(format!("php-config does not match PHP {}", host.version).into());
            }
        }
        Ok(Self {
            required,
            shared,
            directory: host.directory,
        })
    }

    pub fn configure(&self, cmd: &mut Command) {
        launch::extensions(cmd, &self.directory, &self.shared);
    }
}

#[derive(serde::Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Packaged {
    required: Vec<String>,
    shared: Vec<String>,
    files: BTreeMap<String, String>,
}

impl Selection {
    pub fn package(&self, root: &Path) -> Result<Option<Packaged>> {
        if self.required.is_empty() {
            return Ok(None);
        }
        let dir = root.join("extensions");
        let mut files = BTreeMap::new();
        if !self.shared.is_empty() {
            stage_modules(&dir, self)?;
            for item in fs::read_dir(&dir)? {
                let item = item?;
                let name = item
                    .file_name()
                    .into_string()
                    .map_err(|_| "invalid module file")?;
                files.insert(name, crate::digest(&fs::read(item.path())?));
            }
            probe(Path::new("php"), &dir, &self.shared, &self.required)?;
        }
        Ok(Some(Packaged {
            required: self.required.clone(),
            shared: self.shared.clone(),
            files,
        }))
    }
}

#[cfg(target_os = "macos")]
fn stage_modules(dir: &Path, selection: &Selection) -> Result<()> {
    fs::create_dir(dir)?;
    crate::macos_runtime::stage(&Host::inspect(None)?.binary, None, dir, selection)
}

#[cfg(not(target_os = "macos"))]
fn stage_modules(_: &Path, _: &Selection) -> Result<()> {
    Err("packaging shared PHP extensions requires macOS".into())
}

impl Packaged {
    pub fn modules(&self) -> &[String] {
        &self.shared
    }

    pub fn write(&self, root: &Path, out: &Path) -> Result<()> {
        if !self.files.is_empty() {
            let dest = out.join("extensions");
            fs::create_dir(&dest)?;
            for name in self.files.keys() {
                fs::copy(root.join("extensions").join(name), dest.join(name))?;
            }
        }
        Ok(())
    }

    pub fn verify(&self, bundle: &Path, root: &Path) -> Result<()> {
        if names(&self.required.join(","))? != self.required
            || Host::inspect(None)?.shared(&self.required) != self.shared
        {
            return Err("invalid bundle extension requirements".into());
        }
        // Only declared module basenames and sequential library names may
        // enter the private directory. No path is taken from the manifest.
        let mut files: Vec<_> = self
            .shared
            .iter()
            .map(|name| format!("{name}.so"))
            .collect();
        if files.is_empty() && !self.files.is_empty() {
            return Err("unexpected bundle extension files".into());
        }
        files.extend(
            (0..self.files.len().saturating_sub(files.len())).map(|i| format!("lib{i}.dylib")),
        );
        for name in files {
            let hash = self
                .files
                .get(&name)
                .ok_or("invalid bundle extension files")?;
            let path = Path::new("extensions").join(name);
            crate::vm::stage(&bundle.join(&path), &root.join(&path), hash)?;
        }
        Ok(())
    }

    pub fn check(&self, root: &Path) -> Result<()> {
        probe(
            Path::new("php"),
            &root.join("extensions"),
            &self.shared,
            &self.required,
        )
    }
}

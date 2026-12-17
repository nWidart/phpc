// Build a host-architecture Mach-O. rustc embeds the staged files in signed,
// read-only data, so no trailer or external archive utility is needed.
use crate::{Result, launch, macos_runtime, vm};
use sha2::{Digest, Sha256};
use std::ffi::OsString;
use std::fmt::Write;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

fn stage_runtime(dir: &Path) -> Result<()> {
    fs::create_dir(dir)?;
    let probe = Command::new("php")
        .args(["-n", "-r", r#"echo json_encode([PHP_BINARY, ini_get('extension_dir').'/opcache.so'], JSON_THROW_ON_ERROR);"#])
        .output()?;
    if !probe.status.success() {
        return Err("cannot locate the PHP runtime".into());
    }
    let [php, opcache]: [PathBuf; 2] = serde_json::from_slice(&probe.stdout)?;
    macos_runtime::stage(&php, &opcache, dir)
}

fn payload(
    root: &Path,
    entry: &str,
    id: Option<&str>,
    files: impl Iterator<Item = String>,
) -> Result<String> {
    let runtime = root.join("runtime");
    let mut names = fs::read_dir(&runtime)?
        .map(|file| file.map(|f| f.file_name()))
        .collect::<std::io::Result<Vec<_>>>()?;
    names.sort();
    let mut hash = Sha256::new();
    let mut source = String::from("const RUNTIME: &[FileData] = &[\n");
    for name in names {
        let path = runtime.join(&name);
        let name = name.to_str().ok_or("invalid runtime filename")?;
        if !fs::symlink_metadata(&path)?.is_file() {
            return Err(format!("expected a regular file: {name}").into());
        }
        hash.update(name.as_bytes());
        hash.update([0]);
        hash.update(Sha256::digest(fs::read(path)?));
        let relative = format!("runtime/{name}");
        writeln!(source, "({name:?}, include_bytes!({relative:?})),")?;
    }
    writeln!(
        source,
        "];\nconst RUNTIME_CACHE: &str = \"phpc-runtime-{:x}\";",
        hash.finalize()
    )?;
    writeln!(source, "const ID: Option<&str> = {id:?};")?;
    writeln!(source, "const ENTRY: &str = {entry:?};")?;
    let native_hash = crate::digest(&fs::read(root.join("native.so"))?);
    writeln!(
        source,
        "const NATIVE_CACHE: &str = \"phpc-native-{native_hash}\";"
    )?;
    source.push_str("const APP: &[FileData] = &[\n");
    let mut hash = Sha256::new();
    for file in files {
        if id.is_none() {
            hash.update(file.as_bytes());
            hash.update([0]);
            hash.update(Sha256::digest(fs::read(root.join(&file))?));
        }
        writeln!(source, "({file:?}, include_bytes!({file:?})),")?;
    }
    writeln!(
        source,
        "];\nconst PROJECT_CACHE: &str = \"phpc-project-{:x}\";",
        hash.finalize()
    )?;
    Ok(source)
}

pub fn composer(entry: &Path, output: &Path) -> Result<()> {
    let project = crate::project::discover(entry)?;
    executable(output, |root| {
        project.stage(root)?;
        stage_runtime(&root.join("runtime"))?;
        payload(
            root,
            &project.entry,
            None,
            project.files.iter().map(|name| format!("app/{name}")),
        )
    })
}

pub fn build(entry: &Path, output: &Path, modules: &[OsString]) -> Result<()> {
    executable(output, |root| {
        let runtime = root.join("runtime");
        stage_runtime(&runtime)?;
        // Generate the file cache with exactly the binaries that will read it.
        let app = vm::compile(entry, modules, root, || {
            launch::loader(
                &runtime.join("php"),
                &runtime.join("opcache.so"),
                root,
                &root.join("native.so"),
            )
        })?;
        payload(
            root,
            &app.entry,
            Some(&app.system_id),
            app.modules
                .keys()
                .map(|name| format!("{}/__phpc__/{name}.bin", app.system_id)),
        )
    })
}

fn executable(output: &Path, prepare: impl FnOnce(&Path) -> Result<String>) -> Result<()> {
    if output.try_exists()? {
        return Err(format!("output already exists: {}", output.display()).into());
    }
    let dir = tempfile::tempdir_in(output.parent().ok_or("missing output name")?)?;
    let root = dir.path().canonicalize()?;
    fs::write(root.join("payload.rs"), prepare(&root)?)?;
    fs::write(root.join("launch.rs"), include_str!("launch.rs"))?;
    fs::write(root.join("launcher.rs"), include_str!("launcher.rs"))?;
    let status = Command::new("rustc")
        .current_dir(&root)
        .args([
            "--edition=2024",
            "-O",
            "-C",
            "strip=symbols",
            "launcher.rs",
            "-o",
            "application",
        ])
        .status()?;
    if !status.success() {
        return Err("failed to compile standalone launcher".into());
    }
    // Publish only the completed executable, with no overwrite race.
    fs::hard_link(root.join("application"), output)?;
    Ok(())
}

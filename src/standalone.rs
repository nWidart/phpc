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

fn payload(root: &Path, app: &vm::Compiled) -> Result<String> {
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
    writeln!(source, "const ID: &str = {:?};", app.system_id)?;
    writeln!(source, "const ENTRY: &str = {:?};", app.entry)?;
    let native_hash = crate::digest(&fs::read(root.join("native.so"))?);
    writeln!(
        source,
        "const NATIVE_CACHE: &str = \"phpc-native-{native_hash}\";"
    )?;
    source.push_str("const APP: &[FileData] = &[\n");
    for module in app.modules.keys() {
        let file = format!("{}/__phpc__/{module}.bin", app.system_id);
        writeln!(source, "({file:?}, include_bytes!({file:?})),")?;
    }
    source.push_str("];\n");
    Ok(source)
}

pub fn build(entry: &Path, output: &Path, modules: &[OsString]) -> Result<()> {
    if output.try_exists()? {
        return Err(format!("output already exists: {}", output.display()).into());
    }
    let dir = tempfile::tempdir_in(output.parent().ok_or("missing output name")?)?;
    let root = dir.path().canonicalize()?;
    let runtime = root.join("runtime");
    stage_runtime(&runtime)?;
    // Generate the file cache with exactly the binaries that will read it.
    let app = vm::compile(entry, modules, &root, || {
        launch::loader(
            &runtime.join("php"),
            &runtime.join("opcache.so"),
            &root,
            &root.join("native.so"),
        )
    })?;
    fs::write(root.join("payload.rs"), payload(&root, &app)?)?;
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

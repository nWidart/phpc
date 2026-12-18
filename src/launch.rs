// Shared by phpc and the generated launcher. Keep this module std-only.
use std::path::Path;
use std::process::Command;

pub fn extensions(cmd: &mut Command, dir: &Path, shared: &[impl AsRef<str>]) {
    for name in shared {
        let name = name.as_ref();
        cmd.arg("-d")
            .arg(format!("extension={}/{name}.so", dir.display()))
            .arg("-d")
            .arg(format!("phpc.required[{name}]=1"));
    }
}

pub fn loader(
    php: &Path,
    opcache: &Path,
    root: &Path,
    native: &Path,
    dir: &Path,
    shared: &[impl AsRef<str>],
) -> Command {
    let mut cmd = Command::new(php);
    cmd.args(["-n", "-d", "display_errors=stderr"])
        .arg("-d")
        .arg(format!("zend_extension={}", opcache.display()))
        .args([
            "-d",
            "opcache.enable_cli=1",
            "-d",
            "opcache.file_cache_only=1",
            "-d",
            "opcache.validate_timestamps=0",
            "-d",
            "opcache.file_update_protection=0",
            "-d",
            "opcache.file_cache_consistency_checks=1",
        ])
        .arg("-d")
        .arg(format!("opcache.file_cache={}", root.display()));
    extensions(&mut cmd, dir, shared);
    cmd.arg("-d").arg(format!("extension={}", native.display()));
    cmd
}

pub fn paths<'a>(
    root: &Path,
    names: impl Iterator<Item = &'a str>,
) -> std::io::Result<std::path::PathBuf> {
    let path = root.join("paths.idx");
    std::fs::write(&path, names.collect::<Vec<_>>().join("\n"))?;
    Ok(path)
}

pub fn application(
    mut cmd: Command,
    root: &Path,
    id: &str,
    entry_path: &str,
    paths: Option<&Path>,
) -> std::io::Result<Command> {
    let stub = root.join("entry");
    std::fs::write(&stub, "<?php throw new Error('VM loader unavailable');")?;
    if let Some(paths) = paths {
        cmd.arg("-d").arg(format!("phpc.paths={}", paths.display()));
    }
    // The setup probes use stderr. The application follows php -n.
    cmd.args(["-d", "display_errors=1"])
        .arg("-d")
        .arg(format!("phpc.system_id={id}"))
        .arg("-d")
        .arg(format!("phpc.entry={entry_path}"))
        .arg("-f")
        .arg(stub)
        .arg("--");
    Ok(cmd)
}

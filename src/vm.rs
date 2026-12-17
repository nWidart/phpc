// Experimental trusted, local bundles. Hashes detect damage, not authorship.
use crate::backend::{self, Target};
use crate::{Result, digest, frontend};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::path::Path;
use std::process::{Command, ExitCode};

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    format: u32,
    runtime: String,
    system_id: String,
    extension: String,
    entry: String,
    modules: BTreeMap<String, String>,
}

fn module_name(name: &str) -> Result<&str> {
    if !name.ends_with(".php")
        || name.contains("..")
        || name.split('/').any(|part| part.is_empty() || part == ".")
        || !name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"/_-.".contains(&b))
    {
        return Err(format!("invalid relative PHP module name: {name}").into());
    }
    Ok(name)
}

fn php() -> Command {
    let mut cmd = Command::new("php");
    cmd.args([
        "-n",
        "-d",
        "display_errors=stderr",
        "-d",
        "zend_extension=opcache",
    ]);
    cmd
}

fn capture(cmd: &mut Command) -> Result<String> {
    let output = cmd.output()?;
    if !output.status.success() || !output.stderr.is_empty() {
        return Err(format!(
            "VM preparation failed: {}",
            String::from_utf8_lossy(&output.stderr)
        )
        .into());
    }
    Ok(String::from_utf8(output.stdout)?)
}

// Check the host before loading any bundled native code.
fn runtime() -> Result<String> {
    capture(php().args([
        "-r",
        r#"
if (!extension_loaded('Zend OPcache')) throw new Error('OPcache required');
echo PHP_VERSION, ':', hash_file('sha256', PHP_BINARY), ':',
    hash_file('sha256', ini_get('extension_dir') . '/opcache.so');
"#,
    ]))
}

fn loader(root: &Path) -> Command {
    let mut cmd = php();
    cmd.args([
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
    .arg(format!("opcache.file_cache={}", root.display()))
    .arg("-d")
    .arg(format!("extension={}/native.so", root.display()));
    cmd
}

fn check_id(id: &str) -> Result<()> {
    if id.len() != 32 || !id.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("invalid Zend system ID".into());
    }
    Ok(())
}

pub fn pack(entry: &Path, out: &Path, modules: &[OsString]) -> Result<()> {
    let base = entry.parent().ok_or("missing entry directory")?;
    let name = module_name(
        entry
            .file_name()
            .and_then(|s| s.to_str())
            .ok_or("invalid entry")?,
    )?;
    let mut sources = BTreeMap::new();
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().canonicalize()?;
    sources.insert(name, root.join("main.php"));
    for file in modules {
        let module = module_name(file.to_str().ok_or("invalid module")?)?;
        if sources
            .insert(module, base.join(module).canonicalize()?)
            .is_some()
        {
            return Err(format!("duplicate module: {module}").into());
        }
    }

    let program = frontend::compile(fs::read_to_string(entry)?)?;
    if program.has_payload {
        return Err("cannot pack __halt_compiler() payloads".into());
    }
    let runtime = runtime()?;
    let compile = format!(
        "exit(\\{}\\phpc_compile_module($argv[1], $argv[2]) ? 0 : 1);",
        program.helper_namespace
    );
    backend::emit(program, &root, Target::Vm)?;
    let system_id = capture(loader(&root).args(["-r", "echo PHPC_SYSTEM_ID;"]))?;
    check_id(&system_id)?;
    let cache = root.join(&system_id).join("__phpc__");
    let mut hashes = BTreeMap::new();
    for (module, source) in sources {
        if module != name && frontend::compile(fs::read_to_string(&source)?)?.has_payload {
            return Err("cannot pack __halt_compiler() payloads".into());
        }
        let artifact = cache.join(format!("{module}.bin"));
        if artifact.exists() {
            return Err(format!("module path collision: {module}").into());
        }
        capture(
            loader(&root)
                .args(["-r", &compile, "--"])
                .arg(source)
                .arg(format!("/__phpc__/{module}")),
        )?;
        let bytes =
            fs::read(artifact).map_err(|e| format!("missing compiled module {module}: {e}"))?;
        hashes.insert(module.to_owned(), digest(&bytes));
    }

    let extension = root.join("native.so");
    let manifest = Manifest {
        format: 1,
        runtime,
        system_id,
        extension: digest(&fs::read(&extension)?),
        entry: name.to_owned(),
        modules: hashes,
    };
    fs::create_dir(out)?;
    fs::copy(extension, out.join("native.so"))?;
    for module in manifest.modules.keys() {
        let file = format!("{module}.bin");
        let target = out.join("modules").join(&file);
        fs::create_dir_all(target.parent().unwrap())?;
        fs::copy(cache.join(file), target)?;
    }
    fs::write(
        out.join("manifest.json"),
        serde_json::to_vec_pretty(&manifest)?,
    )?;
    Ok(())
}

fn stage(source: &Path, target: &Path, expected: &str) -> Result<()> {
    let bytes = fs::read(source)
        .map_err(|e| format!("cannot read bundle file {}: {e}", source.display()))?;
    if digest(&bytes) != expected {
        return Err(format!("bundle checksum mismatch: {}", source.display()).into());
    }
    fs::create_dir_all(target.parent().unwrap())?;
    fs::write(target, bytes)?;
    Ok(())
}

pub fn execute(bundle: &Path, args: &[OsString]) -> Result<ExitCode> {
    let manifest: Manifest = serde_json::from_slice(&fs::read(bundle.join("manifest.json"))?)?;
    if manifest.format != 1 || !manifest.modules.contains_key(&manifest.entry) {
        return Err("invalid VM bundle".into());
    }
    check_id(&manifest.system_id)?;
    if manifest.runtime != runtime()? {
        return Err("bundle requires the original PHP and OPcache builds".into());
    }

    // Only the verified bytes enter a private, disposable OPcache tree.
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().canonicalize()?;
    stage(
        &bundle.join("native.so"),
        &root.join("native.so"),
        &manifest.extension,
    )?;
    let cache = root.join(&manifest.system_id).join("__phpc__");
    for (module, hash) in &manifest.modules {
        let file = format!("{}.bin", module_name(module)?);
        stage(&bundle.join("modules").join(&file), &cache.join(file), hash)?;
    }
    let stub = root.join("entry");
    fs::write(&stub, "<?php throw new Error('VM loader unavailable');")?;
    let status = loader(&root)
        .arg("-d")
        .arg(format!("phpc.system_id={}", manifest.system_id))
        .arg("-d")
        .arg(format!("phpc.entry=/__phpc__/{}", manifest.entry))
        .arg("-f")
        .arg(stub)
        .arg("--")
        .args(args)
        .status()?;
    Ok(ExitCode::from(status.code().unwrap_or(1) as u8))
}

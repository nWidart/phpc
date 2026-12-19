// Experimental trusted, local bundles. Hashes detect damage, not authorship.
use crate::backend::{self, Target};
use crate::{Result, digest, extensions, frontend, launch};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::path::Path;
use std::process::{Command, ExitCode};

mod files;
pub(crate) use files::pack as pack_files;

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    format: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    local_root: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    files: Option<files::Files>,
    runtime: String,
    system_id: String,
    extension: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    extensions: Option<extensions::Packaged>,
    entry: String,
    modules: BTreeMap<String, String>,
}

// Only directory bundles need a fingerprint of a separate host installation.
pub struct Compiled {
    pub system_id: String,
    pub entry: String,
    pub modules: BTreeMap<String, String>,
}

pub(crate) fn module_name(name: &str, dependency: bool) -> Result<&str> {
    if !(name.ends_with(".php") || (dependency && name.ends_with(".inc")))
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

// The tokenizer lacks a filename and the cache compiler sees a rewritten
// script. On rejection ask the CLI to compile (never execute) the original.
#[derive(Debug)]
pub struct CompileError(pub std::process::Output);

impl std::fmt::Display for CompileError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("PHP compilation failed")
    }
}

impl std::error::Error for CompileError {}

fn module_error(path: &Path, original: Box<dyn std::error::Error>) -> Box<dyn std::error::Error> {
    let Ok(path) = path.canonicalize() else {
        return original;
    };
    let Ok(mut output) = Command::new("php").args(["-n", "-l"]).arg(&path).output() else {
        return original;
    };
    // Only strip the exact lint trailer. Never relabel a setup, rewrite,
    // cache or tool failure as a source error.
    let trailer = format!("Errors parsing {}\n", path.display());
    if output.status.code() != Some(255) || !output.stdout.ends_with(trailer.as_bytes()) {
        return original;
    }
    output.stdout.truncate(output.stdout.len() - trailer.len());
    Box::new(CompileError(output))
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

fn host_loader(root: &Path, extensions: Option<&extensions::Packaged>) -> Command {
    launch::loader(
        Path::new("php"),
        Path::new("opcache"),
        root,
        &root.join("native.so"),
        &root.join("extensions"),
        extensions.map_or(&[], extensions::Packaged::modules),
    )
}

fn check_id(id: &str) -> Result<()> {
    if id.len() != 32 || !id.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("invalid Zend system ID".into());
    }
    Ok(())
}

// Both the OPcache tree and php -d keys contain this path. Reject absolute
// resets, parent components and INI metacharacters even on manifest input.
fn module_root(local: Option<&str>) -> Result<&str> {
    let Some(path) = local else {
        return Ok("/__phpc__");
    };
    if !path.starts_with('/')
        || path.split('/').nth(1) == Some("__phpc__")
        || path[1..].split('/').any(|p| matches!(p, "" | "." | ".."))
        || !path
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"/_-. ".contains(&b))
    {
        return Err("invalid local root".into());
    }
    Ok(path)
}

fn register_local(cmd: &mut Command, path: &str) {
    cmd.arg("-d").arg(format!("phpc.modules[{path}]=1"));
}

fn cache_module(
    mut cmd: Command,
    namespace: &str,
    source: &Path,
    path: &str,
    physical: bool,
) -> Result<()> {
    // Record nonfatal compiler diagnostics in the cached module. Suppress
    // their immediate display here so PHP emits them once, when loaded.
    let compile = format!(
        "exit(@\\{}\\phpc_compile_module($argv[1], $argv[2]) ? 0 : 1);",
        namespace
    );
    if physical {
        register_local(&mut cmd, path);
    }
    capture(
        cmd.args(["-d", "opcache.record_warnings=1", "-r", &compile, "--"])
            .arg(source)
            .arg(path),
    )?;
    Ok(())
}

// Source-free bundles keep the bytecode before __halt_compiler(), including
// __COMPILER_HALT_OFFSET__, but never ship the bytes after it. Refuse files
// that name a way to locate that payload. src/source.php applies the same rule.
const PAYLOAD_READERS: [&str; 3] = ["__COMPILER_HALT_OFFSET__", "__FILE__", "Phar"];

fn check_payload(source: &str, file: &Path) -> Result<()> {
    let source = source.to_ascii_lowercase();
    match PAYLOAD_READERS
        .iter()
        .find(|name| source.contains(&name.to_ascii_lowercase()))
    {
        Some(name) => Err(format!(
            "cannot pack __halt_compiler() payloads read through {name} in {}: \
             source-free bundles omit the payload",
            file.display()
        )
        .into()),
        None => Ok(()),
    }
}

fn compile_entry(entry: &Path, diagnostic: &Path, root: &Path, physical: bool) -> Result<String> {
    let bytes = fs::read(entry)?;
    // PHP accepts binary strings and non-UTF-8 encodings. With a physical
    // file available, Zend can compile those bytes without any Rust rewrite.
    let (program, opaque) = match String::from_utf8(bytes) {
        Ok(source) => (
            frontend::compile(source).map_err(|e| module_error(diagnostic, e))?,
            None,
        ),
        Err(error) if physical => {
            let bytes = error.into_bytes();
            let program = crate::ir::Program {
                source: String::new(),
                has_payload: true,
                native: Vec::new(),
                helper_namespace: format!("Phpc_{}", digest(&bytes)),
            };
            (program, Some(bytes))
        }
        Err(error) => return Err(error.into()),
    };
    if !physical && program.has_payload {
        check_payload(&program.source, diagnostic)?;
    }
    let namespace = program.helper_namespace.clone();
    backend::emit(program, root, Target::Vm)?;
    if let Some(bytes) = opaque {
        fs::write(root.join("main.php"), bytes)?;
    }
    Ok(namespace)
}

pub fn compile(
    entry: &Path,
    modules: &[OsString],
    root: &Path,
    local: Option<&str>,
    original_dir: Option<&Path>,
    loader: impl Fn() -> Command,
) -> Result<Compiled> {
    let prefix = module_root(local)?;
    let base = entry.parent().ok_or("missing entry directory")?;
    let name = module_name(
        entry
            .file_name()
            .and_then(|s| s.to_str())
            .ok_or("invalid entry")?,
        false,
    )?;
    let mut sources = BTreeMap::new();
    sources.insert(name, root.join("main.php"));
    for file in modules {
        let module = module_name(file.to_str().ok_or("invalid module")?, true)?;
        let source = base.join(module).canonicalize()?;
        if local.is_some() && source != base.join(".").canonicalize()?.join(module) {
            return Err(
                format!("local module resolves outside its declared path: {module}").into(),
            );
        }
        if sources.insert(module, source).is_some() {
            return Err(format!("duplicate module: {module}").into());
        }
    }

    let diagnostic_dir = original_dir.unwrap_or(base);
    let namespace = if local.is_some() || modules.is_empty() {
        // Physical bundles keep dependencies intact for reading and relocation.
        compile_entry(entry, &diagnostic_dir.join(name), root, local.is_some())?
    } else {
        let mut units = Vec::new();
        // Keep entry IDs first regardless of dependency ordering.
        let order: Vec<_> = std::iter::once(name)
            .chain(sources.keys().copied().filter(|m| *m != name))
            .collect();
        for module in order {
            let path = if module == name {
                entry
            } else {
                &sources[module]
            };
            let unit =
                frontend::parse(fs::read_to_string(path)?).map_err(|e| module_error(path, e))?;
            if unit.has_payload() {
                check_payload(&unit.source, &diagnostic_dir.join(module))?;
            }
            let dest = root.join(format!("unit-{}.php", units.len()));
            units.push((module, dest.clone(), unit));
            sources.insert(module, dest);
        }
        let program = backend::link_units(units, false)?;
        backend::build_module(&program, root, Target::Vm, crate::laravel::Mode::Off)?;
        program.helper_namespace
    };
    let system_id = capture(loader().args(["-r", "echo PHPC_SYSTEM_ID;"]))?;
    check_id(&system_id)?;
    let cache = root.join(&system_id).join(&prefix[1..]);
    let mut hashes = BTreeMap::new();
    for (module, source) in sources {
        let input = diagnostic_dir.join(module);
        let artifact = cache.join(format!("{module}.bin"));
        if artifact.exists() {
            return Err(format!("module path collision: {module}").into());
        }
        let path = format!("{prefix}/{module}");
        cache_module(loader(), &namespace, &source, &path, local.is_some())
            .map_err(|e| module_error(&input, e))?;
        let bytes =
            fs::read(artifact).map_err(|e| format!("missing compiled module {module}: {e}"))?;
        hashes.insert(module.to_owned(), digest(&bytes));
    }

    Ok(Compiled {
        system_id,
        entry: name.to_owned(),
        modules: hashes,
    })
}

pub fn pack(
    entry: &Path,
    out: &Path,
    modules: &[OsString],
    local: bool,
    selection: &extensions::Selection,
) -> Result<()> {
    let local_root = if local {
        if entry.is_symlink() {
            return Err("local entry cannot be a symlink".into());
        }
        let path = entry.canonicalize()?;
        Some(
            path.parent()
                .and_then(Path::to_str)
                .ok_or("invalid local root")?
                .to_owned(),
        )
    } else {
        None
    };
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().canonicalize()?;
    let extensions = selection.package(&root)?;
    let app = compile(entry, modules, &root, local_root.as_deref(), None, || {
        host_loader(&root, extensions.as_ref())
    })?;
    write_bundle(out, &root, app, local_root, None, extensions)
}

fn write_bundle(
    out: &Path,
    root: &Path,
    app: Compiled,
    local_root: Option<String>,
    files: Option<files::Files>,
    extensions: Option<extensions::Packaged>,
) -> Result<()> {
    let extension = root.join("native.so");
    let manifest = Manifest {
        // Preserve the distinction between virtual, local and file-backed
        // layouts. Old readers must reject bundles requiring extra modules.
        format: (if extensions.is_some() { 3 } else { 0 })
            + if files.is_some() {
                3
            } else if local_root.is_some() {
                2
            } else {
                1
            },
        files,
        extensions,
        local_root,
        runtime: runtime()?,
        system_id: app.system_id,
        extension: digest(&fs::read(&extension)?),
        entry: app.entry,
        modules: app.modules,
    };
    let prefix = module_root(manifest.local_root.as_deref())?;
    let cache = root.join(&manifest.system_id).join(&prefix[1..]);
    crate::create_output(out)?;
    if let Some(files) = &manifest.files {
        files.write(root, out)?;
    }
    if let Some(ext) = &manifest.extensions {
        ext.write(root, out)?;
    }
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

fn verified(source: &Path, expected: &str) -> Result<Vec<u8>> {
    let bytes = fs::read(source)
        .map_err(|e| format!("cannot read bundle file {}: {e}", source.display()))?;
    if digest(&bytes) != expected {
        return Err(format!("bundle checksum mismatch: {}", source.display()).into());
    }
    Ok(bytes)
}

pub(crate) fn stage(source: &Path, target: &Path, expected: &str) -> Result<()> {
    let bytes = verified(source, expected)?;
    fs::create_dir_all(target.parent().unwrap())?;
    fs::write(target, bytes)?;
    Ok(())
}

pub fn execute(bundle: &Path, args: &[OsString]) -> Result<ExitCode> {
    let manifest: Manifest = serde_json::from_slice(&fs::read(bundle.join("manifest.json"))?)?;
    if !matches!(
        (
            manifest.format,
            manifest.local_root.is_some(),
            manifest.files.is_some(),
            manifest.extensions.is_some()
        ),
        (1, false, false, false)
            | (2, true, false, false)
            | (3, true, true, false)
            | (4, false, false, true)
            | (5, true, false, true)
            | (6, true, true, true)
    ) || !manifest.modules.contains_key(&manifest.entry)
    {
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
    let packed = module_root(manifest.local_root.as_deref())?;
    let current = manifest
        .files
        .as_ref()
        .map(|files| files.verify(bundle, &manifest, &root))
        .transpose()?;
    let prefix = current.as_deref().unwrap_or(packed);
    let cache = root.join(&manifest.system_id).join(&prefix[1..]);
    if let Some(ext) = &manifest.extensions {
        ext.verify(bundle, &root)?;
    }
    let mut cmd = host_loader(&root, manifest.extensions.as_ref());
    for (module, hash) in &manifest.modules {
        let file = format!("{}.bin", module_name(module, module != &manifest.entry)?);
        let source = bundle.join("modules").join(&file);
        if packed == prefix {
            stage(&source, &cache.join(file), hash)?;
        } else {
            verified(&source, hash)?;
        }
        if manifest.local_root.is_some() {
            register_local(&mut cmd, &format!("{prefix}/{module}"));
        }
    }
    if let Some(ext) = &manifest.extensions {
        ext.check(&root)?;
    }
    if let Some(files) = &manifest.files
        && packed != prefix
    {
        files.relocate(&root, prefix, &manifest)?;
    }
    let paths = if manifest.local_root.is_none() {
        Some(launch::paths(
            &root,
            manifest.modules.keys().map(String::as_str),
        )?)
    } else {
        None
    };
    let status = launch::application(
        cmd,
        &root,
        &manifest.system_id,
        &format!("{prefix}/{}", manifest.entry),
        paths.as_deref(),
    )?
    .args(args)
    .status()?;
    Ok(crate::php_exit(status))
}

// Mixed builds select path-independent vendor classes. Strict builds supply all PHP paths.
#[cfg(target_os = "macos")]
pub fn compile_project(
    root: &Path,
    namespace: &str,
    project: &crate::project::Project,
    shared: &[String],
    plan: Option<&crate::source::Plan>,
) -> Result<(String, std::collections::BTreeSet<String>)> {
    use std::io::Write;
    let runtime = root.join("runtime");
    let loader = || {
        launch::loader(
            &runtime.join("php"),
            &runtime.join("opcache.so"),
            root,
            &root.join("native.so"),
            &runtime,
            shared,
        )
    };
    let (system, modules) = project_modules(root, namespace, project, plan, loader)?;
    let cache = root.join(&system).join("__phpc__");
    let mut data = fs::File::create(root.join("modules.bin"))?;
    let mut index = fs::File::create(root.join("modules.idx"))?;
    // Keep the digests in the launcher only, in the same order as the index.
    let mut hashes = fs::File::create(root.join("modules.sha256"))?;
    let mut offset = 0;
    let mut total = 0;
    for name in &modules {
        let bytes = fs::read(cache.join(format!("{name}.bin")))
            .map_err(|e| format!("missing compiled module {name}: {e}"))?;
        let compressed = crate::packaging::compress(&bytes)?;
        let stored = compressed.as_deref().unwrap_or(&bytes);
        hashes.write_all(&crate::standalone::block_hashes(&bytes))?;
        writeln!(index, "{offset} {} {} {name}", stored.len(), bytes.len())?;
        data.write_all(stored)?;
        offset += stored.len();
        total += bytes.len();
    }
    println!(
        "{} {} VM modules ({total} bytes, {offset} stored)",
        modules.len(),
        if plan.is_some() {
            "source-free"
        } else {
            "vendor"
        }
    );
    Ok((system, modules))
}

#[cfg(any(target_os = "macos", target_os = "linux"))]
pub fn project_modules(
    root: &Path,
    namespace: &str,
    project: &crate::project::Project,
    plan: Option<&crate::source::Plan>,
    loader: impl Fn() -> Command,
) -> Result<(String, std::collections::BTreeSet<String>)> {
    use std::collections::BTreeSet;
    let candidates: Vec<_> = if let Some(plan) = plan {
        plan.modules.iter().collect()
    } else {
        project
            .vendor_classes
            .iter()
            .filter(|path| {
                module_name(path, false).is_ok()
                    && path.len() < 1024
                    && !path.ends_with(".blade.php")
                    && *path != &project.entry
                    && project.files.binary_search(path).is_ok()
            })
            .collect()
    };
    let mut modules = BTreeSet::new();
    let system = capture(loader().args(["-r", "echo PHPC_SYSTEM_ID;"]))?;
    check_id(&system)?;
    // Strict modules replay compiler warnings from bytecode on first load.
    let suppress = if plan.is_some() { "@" } else { "" };
    let mixed = if plan.is_some() { "false" } else { "true" };
    let compile = format!(
        r#"
if ({mixed}) $physical = [T_FILE, T_DIR, T_HALT_COMPILER, T_INCLUDE, T_INCLUDE_ONCE, T_REQUIRE, T_REQUIRE_ONCE];
foreach (array_slice($argv, 1) as $path) {{
    $file = getcwd().'/app/'.$path;
    if ({mixed}) foreach (PhpToken::tokenize(file_get_contents($file)) as $token) {{
        if ($token->is($physical)) continue 2;
    }}
    if (!{suppress}\{namespace}\phpc_compile_module($file, '/__phpc__/'.$path)) {{
        throw new RuntimeException("cannot compile $path");
    }}
    echo $path, PHP_EOL;
}}"#
    );
    // Bound both the argument list and compiler memory. No module is executed.
    for group in candidates.chunks(128) {
        let mut cmd = loader();
        if plan.is_some() {
            cmd.args(["-d", "opcache.record_warnings=1"]);
        }
        let compiled = capture(
            cmd.current_dir(root)
                .args(["-r", &compile, "--"])
                .args(group),
        )?;
        for path in compiled.lines() {
            if !group.iter().any(|name| *name == path) {
                return Err(format!("unexpected module compiler output: {path}").into());
            }
            modules.insert(path.to_owned());
        }
    }
    if modules.is_empty() {
        return Err("no eligible vendor classes, generate an optimized Composer class map".into());
    }
    if let Some(plan) = plan
        && modules.len() != plan.modules.len()
    {
        return Err("incomplete source-free VM compilation".into());
    }
    Ok((system, modules))
}

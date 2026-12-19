// VM bundles for the pinned, statically linked PHP toolchain.
mod budget;
mod extensions;
mod sdk;
mod serve;
pub use serve::serve;
mod web;
use crate::{Result, digest, launch, vm};
use std::collections::BTreeMap;
use std::env;
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io::{Read, Write};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::OpenOptionsExt;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Command;
pub use web::laravel::audit as audit_laravel;

// A packaged compiler can be invoked through a symlink outside its SDK.
// Never infer a runtime from the application directory or a bare phpc on PATH.
pub fn activate_sdk() -> Result<()> {
    let exe = env::current_exe()?.canonicalize()?;
    let Some(bin) = exe.parent().filter(|p| p.ends_with("bin")) else {
        return Ok(());
    };
    let Some(dir) = bin.parent() else {
        return Ok(());
    };
    if !dir.join("sdk.json").is_file() && !dir.join("embedded.version").is_file() {
        return Ok(());
    }
    // Explicit overrides are validated by the embedded build as before.
    if let Some(selected) = env::var_os("PHPC_EMBED_RUNTIME")
        && Path::new(&selected).canonicalize().ok().as_deref() != Some(dir)
    {
        return Ok(());
    }
    if !["sdk.json", "embedded.version", "bin/php", "bin/php-config"]
        .iter()
        .all(|file| dir.join(file).is_file())
    {
        return Err("incomplete phpc SDK. Reinstall the whole archive".into());
    }
    if dir.to_string_lossy().contains(char::is_whitespace) {
        return Err("extract the phpc SDK to a path without whitespace".into());
    }
    activate(dir)
}

fn activate(dir: &Path) -> Result<()> {
    let bin = dir.join("bin");
    // The existing tokenizer, lint probes and extension builder all use PATH.
    // Scope the toolchain to this build, without changing the caller's environment.
    let path = env::var_os("PATH").unwrap_or_default();
    if env::var_os("PHPC_EMBED_RUNTIME").is_none()
        || env::split_paths(&path).next().as_ref() != Some(&bin)
    {
        let path = env::join_paths(
            std::iter::once(bin.clone()).chain(env::split_paths(&path).filter(|p| p != &bin)),
        )?;
        return Err(Command::new(env::current_exe()?)
            .args(env::args_os().skip(1))
            .env("PHPC_EMBED_RUNTIME", dir)
            .env("PATH", path)
            .exec()
            .into());
    }
    Ok(())
}

fn toolchain(web: bool) -> Result<(PathBuf, PathBuf)> {
    let dir = env::var_os("PHPC_EMBED_RUNTIME").ok_or(
        "use the phpc SDK binary or set PHPC_EMBED_RUNTIME to a private PHP install directory",
    )?;
    let dir = PathBuf::from(dir)
        .canonicalize()
        .map_err(|e| format!("cannot open PHPC_EMBED_RUNTIME: {e}"))?;
    activate(&dir)?;
    let opcache = sdk::opcache(&dir, web)?;
    Ok((dir, opcache))
}

const MAX_NAME: usize = 1023 - "/__phpc__/".len();

enum Storage {
    Compressed,
    Raw,
    Selected(BTreeMap<String, u32>),
    Automatic(BTreeMap<String, u32>),
}

impl Storage {
    fn parse(args: &mut &[OsString], web: bool) -> Result<(Self, Option<u64>)> {
        let mode = if web { "--web" } else { "--embedded" };
        let mut storage = Self::Compressed;
        let mut budget = None;
        while let Some((flag, rest)) = args.split_first() {
            if let Some(value) = flag.as_bytes().strip_prefix(b"--binary-budget=") {
                if budget.is_some() {
                    return Err("use --binary-budget only once".into());
                }
                let value = std::str::from_utf8(value).unwrap_or_default();
                budget = Some(
                    value
                        .parse::<u64>()
                        .ok()
                        .filter(|n| *n > 0 && n.to_string() == value)
                        .ok_or("--binary-budget requires a positive decimal byte count")?,
                );
            } else if matches!(storage, Self::Compressed) && flag == "--raw-modules" {
                storage = Self::Raw;
            } else if let Some(path) = flag.as_bytes().strip_prefix(b"--raw-modules=")
                && matches!(storage, Self::Compressed)
            {
                if path.is_empty() {
                    return Err("--raw-modules= requires a module trace file".into());
                }
                let path = Path::new(OsStr::from_bytes(path));
                storage = Self::Selected(
                    read_trace(path)
                        .map_err(|e| format!("module trace {}: {e}", path.display()))?,
                );
            } else {
                break;
            }
            *args = rest;
        }
        if args
            .iter()
            .any(|arg| arg == "--binary-budget" || arg.as_bytes().starts_with(b"--binary-budget="))
        {
            return Err(format!(
                "use --binary-budget=BYTES once, immediately after {mode} with any module trace"
            )
            .into());
        }
        if args
            .iter()
            .any(|arg| arg == "--raw-modules" || arg.as_bytes().starts_with(b"--raw-modules="))
        {
            return Err(format!(
                "use --raw-modules[=TRACE] once, immediately after {mode} with any budget"
            )
            .into());
        }
        if budget.is_some() && matches!(storage, Self::Raw) {
            return Err("--binary-budget cannot force all modules raw, omit --raw-modules or provide a trace".into());
        }
        Ok((storage, budget))
    }

    fn compress(&self, name: &str) -> bool {
        match self {
            Self::Compressed | Self::Automatic(_) => true,
            Self::Raw => false,
            Self::Selected(names) => !names.contains_key(name),
        }
    }
}

fn read_trace(path: &Path) -> Result<BTreeMap<String, u32>> {
    const MAX_BYTES: usize = 8 * 1024 * 1024;
    const MAX_LINES: usize = 100_000;
    // Do not block on a FIFO. Bound the read even if the file grows.
    let file = fs::File::options()
        .read(true)
        .custom_flags(libc::O_NONBLOCK)
        .open(path)?;
    if !file.metadata()?.is_file() {
        return Err("expected a regular file".into());
    }
    let mut trace = String::new();
    file.take(MAX_BYTES as u64 + 1).read_to_string(&mut trace)?;
    if trace.len() > MAX_BYTES {
        return Err("exceeds 8 MiB".into());
    }
    let mut names = BTreeMap::new();
    for (i, line) in trace.lines().enumerate() {
        if i >= MAX_LINES {
            return Err("exceeds 100000 records".into());
        }
        // Composer can also emit extensionless scripts and compiled templates.
        let name = line
            .strip_prefix("phpc_vm ")
            .filter(|name| {
                name.len() <= MAX_NAME
                    && !name.contains("..")
                    && !name.split('/').any(|part| part.is_empty() || part == ".")
                    && name
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"/_-.@".contains(&b))
            })
            .ok_or_else(|| format!("line {}: expected phpc_vm <relative module name>", i + 1))?;
        *names.entry(name.to_owned()).or_default() += 1;
    }
    if names.is_empty() {
        return Err("empty module trace".into());
    }
    Ok(names)
}

#[derive(Debug)]
struct Image<'a> {
    name: &'a str,
    resource: bool,
    len: usize,
    stored: usize,
}

struct Writer {
    data: fs::File,
    header: std::io::BufWriter<fs::File>,
    offset: usize,
    integrity: Option<web::Integrity>,
}

impl Writer {
    fn new(root: &Path, app: &vm::Compiled, web: bool) -> Result<Self> {
        Ok(Self {
            data: fs::File::create(root.join("images.bin"))?,
            header: std::io::BufWriter::new(fs::File::create(root.join("images.h"))?),
            offset: 0,
            integrity: web.then(|| web::Integrity::new(&app.entry)),
        })
    }

    fn write(&mut self, image: &Image, stored: &[u8]) -> Result<()> {
        // Resource names can include quotes, spaces and non-ASCII characters.
        write!(self.header, "{{\"")?;
        for byte in image.name.bytes() {
            write!(self.header, "\\x{byte:02x}")?;
        }
        writeln!(
            self.header,
            "\", {}, {}, {}, {}}},",
            self.offset,
            stored.len(),
            image.len,
            u8::from(image.resource)
        )?;
        if let Some(integrity) = &mut self.integrity {
            integrity.record(image.name, image.resource, image.len, stored);
        }
        self.data.write_all(stored)?;
        self.offset += stored.len();
        Ok(())
    }
}

fn images<'a>(
    root: &Path,
    app: &'a vm::Compiled,
    resources: &'a [String],
    storage: &Storage,
    assets: Option<&web::Assets>,
) -> Result<Vec<Image<'a>>> {
    let cache = root.join(&app.system_id).join("__phpc__");
    let mut writer = Writer::new(root, app, assets.is_some())?;
    let mut layout = Vec::new();
    let mut files = std::collections::BTreeMap::new();
    for (name, hash) in &app.modules {
        files.insert(name, Some(hash));
    }
    for name in resources {
        if files.insert(name, None).is_some() {
            return Err(format!("duplicate embedded path {name}").into());
        }
    }
    for (name, hash) in files {
        if name.len() > MAX_NAME {
            return Err("embedded path too long".into());
        }
        let bytes = if let Some(expected) = hash {
            let bytes = fs::read(cache.join(format!("{name}.bin")))?;
            if digest(&bytes) != *expected {
                return Err(format!("changed VM module {name}").into());
            }
            if assets.is_some()
                && !bytes
                    .strip_prefix(b"OPCACHE\0")
                    .is_some_and(|header| header.starts_with(app.system_id.as_bytes()))
            {
                return Err(format!("invalid web VM image header: {name}").into());
            }
            bytes
        } else {
            fs::read(root.join("app").join(name))?
        };
        let compressed = if hash.is_some() && storage.compress(name) {
            crate::packaging::compress(&bytes)?
        } else {
            None
        };
        let stored = compressed.as_deref().unwrap_or(&bytes);
        let image = Image {
            name,
            resource: hash.is_none(),
            len: bytes.len(),
            stored: stored.len(),
        };
        writer.write(&image, stored)?;
        layout.push(image);
    }
    writer.header.flush()?;
    if let (Some(assets), Some(mut integrity)) = (assets, writer.integrity) {
        let public_size = assets.append(&mut writer.data, &mut integrity)?;
        integrity.finish(root, writer.offset, public_size)?;
    }
    let assembly = if cfg!(target_os = "macos") {
        r#"
.section __TEXT,__phpc,regular
.globl _phpc_images
_phpc_images:
.incbin "images.bin"
"#
    } else {
        r#"
.section .phpc,"a",%progbits
.globl phpc_images
.hidden phpc_images
phpc_images:
.incbin "images.bin"
.section .note.GNU-stack,"",%progbits
"#
    };
    fs::write(root.join("images.s"), assembly)?;
    Ok(layout)
}

// Settings are emitted into a C string literal. Accept only the numeric
// spellings supported by the linked CLI profile, without arbitrary suffixes.
fn valid_setting(key: &str, value: &str) -> bool {
    let (digits, range) = match key {
        "precision" | "serialize_precision" => (value, -1..=100),
        "zend.assertions" => (value, -1..=1),
        "zend.enable_gc" | "assert.exception" | "zend.exception_ignore_args" => (value, 0..=1),
        "zend.exception_string_param_max_len" => (value, 0..=1_000_000),
        "error_reporting" => (value, -1..=i32::MAX),
        "memory_limit" => match value.strip_suffix(['M', 'm']) {
            Some(mib) => (mib, 1..=256),
            None => (value, 1..=268_435_456),
        },
        _ => return false,
    };
    digits
        .parse::<i32>()
        .is_ok_and(|n| range.contains(&n) && n.to_string() == digits)
}

pub fn build(args: &[OsString]) -> Result<()> {
    build_for(args, None)
}

pub fn build_web(args: &[OsString]) -> Result<()> {
    build_for(args, Some(web::Host::Site))
}

fn build_for(mut args: &[OsString], web_host: Option<web::Host>) -> Result<()> {
    let web = web_host.is_some();
    let (mut storage, budget) = Storage::parse(&mut args, web)?;
    let automatic = budget.is_some() && matches!(storage, Storage::Compressed);
    let auto = args.first().is_some_and(|s| s == "--auto-extensions");
    let mut manual = Vec::new();
    if auto {
        args = &args[1..];
        while let [flag, name, rest @ ..] = args
            && flag == "--extension"
        {
            manual.push(name.to_str().ok_or("invalid extension name")?);
            args = rest;
        }
    }
    // Apply the same settings to the producer and the linked runtime, including
    // those that affect constant folding and assertion code generation.
    let mut settings = Vec::new();
    while let [flag, pair, rest @ ..] = args
        && flag == "-d"
    {
        let pair = pair.to_str().ok_or("invalid embedded directive")?;
        let (key, value) = pair.split_once('=').ok_or("expected name=value")?;
        if !valid_setting(key, value) {
            return Err(format!("unsupported embedded directive {pair}").into());
        }
        settings.push(pair);
        args = rest;
    }
    let server_build = matches!(web_host, Some(web::Host::Site));
    let public = if server_build && args.first().is_some_and(|s| s == "--public-root") {
        let path = args.get(1).ok_or("--public-root requires a directory")?;
        args = &args[2..];
        Some(Path::new(path))
    } else {
        None
    };
    let laravel = server_build && args.first().is_some_and(|s| s == "--trust-laravel");
    let (composer, policy, args) = match args {
        [flag, opt, policy, rest @ ..]
            if (laravel || flag == "--composer") && opt == "--policy" =>
        {
            (true, Some(Path::new(policy)), rest)
        }
        [flag, rest @ ..] if laravel || flag == "--composer" => (true, None, rest),
        _ => (false, None, args),
    };
    let (entry, output, modules, composer) = if server_build {
        web::inputs(args, composer)?
    } else {
        let [entry, output, modules @ ..] = args else {
            return Err("--embedded requires an entry and output".into());
        };
        if (composer && !modules.is_empty()) || entry.to_string_lossy().starts_with("--") {
            return Err("invalid --embedded arguments".into());
        }
        (Path::new(entry), Path::new(output), modules, composer)
    };
    if output.try_exists()? {
        return Err("output already exists".into());
    }
    let (runtime, opcache) = toolchain(server_build)?;
    let server = if server_build {
        Some(web::library(&runtime)?)
    } else {
        None
    };
    let scratch = tempfile::tempdir()?;
    let root = scratch.path().canonicalize()?;
    let producer = |selected| extensions::producer(&runtime, &root, selected, web);
    let loader = |producer: &Path| {
        let mut cmd = launch::loader(
            producer,
            &opcache,
            &root,
            &root.join("native.so"),
            &root,
            &[] as &[&str],
        );
        for pair in &settings {
            cmd.args(["-d", pair]);
        }
        cmd
    };
    if server_build && (entry.is_symlink() || entry.parent().is_some_and(Path::is_symlink)) {
        return Err("web entry and document root must not be symlinks".into());
    }
    let mut laravel_assets = None;
    let mut document_root = None;
    if public.is_some() && !composer {
        return Err("--public-root requires a Composer web build".into());
    }
    let (app, mut resources) = if composer {
        let include = crate::source::policy_include(policy)?;
        let mut project = if automatic {
            crate::project::discover_for_budget(entry, server_build, &include)?
        } else if server_build {
            crate::project::discover_web(entry, &include)?
        } else {
            crate::project::discover_with(entry, &Default::default(), &include)?
        };
        if automatic {
            storage = Storage::Automatic(std::mem::take(&mut project.priorities));
        }
        if let Some(dir) = public {
            let name = web::document_root(&project.root, dir)?;
            if laravel && name != "public" {
                return Err("Laravel requires --public-root public".into());
            }
            document_root = Some(name);
        }
        if server_build && !laravel && project.packages.iter().any(|p| p == "laravel/framework") {
            eprintln!(
                "phpc: for Laravel, review `phpc audit --laravel public/index.php` before using `--trust-laravel` to boot the app and prepare Blade"
            );
        }
        let namespace =
            project.stage(&root, crate::backend::Target::Vm, crate::laravel::Mode::Off)?;
        let plan = if laravel {
            let (plan, assets) = web::laravel::prepare(&mut project, &root, policy)?;
            laravel_assets = Some(assets);
            plan
        } else {
            crate::packaging::strict_plan(&project, &root, policy)?
        };
        let selected = if auto || web {
            let files: Vec<_> = plan
                .modules
                .iter()
                .map(|name| root.join("app").join(name))
                .collect();
            extensions::select(&runtime, &root, &files, &project.extensions, &manual, auto)?
        } else {
            None
        };
        let producer = producer(selected)?;
        let (system_id, names) =
            vm::project_modules(&root, &namespace, &project, Some(&plan), || {
                loader(&producer)
            })?;
        let cache = root.join(&system_id).join("__phpc__");
        let mut modules = std::collections::BTreeMap::new();
        for name in names {
            let hash = digest(&fs::read(cache.join(format!("{name}.bin")))?);
            modules.insert(name, hash);
        }
        (
            vm::Compiled {
                system_id,
                entry: project.entry,
                modules,
            },
            plan.resources,
        )
    } else {
        let selected = if auto || web {
            // Only pass absolute filesystem paths to PHP. A relative path
            // containing :// must never select a stream wrapper while scanning.
            let mut files = vec![entry.canonicalize()?];
            let base = entry.parent().ok_or("missing entry directory")?;
            for module in modules {
                let name = vm::module_name(module.to_str().ok_or("invalid module")?, true)?;
                files.push(base.join(name).canonicalize()?);
            }
            extensions::select(&runtime, &root, &files, &Default::default(), &manual, auto)?
        } else {
            None
        };
        let producer = producer(selected)?;
        (
            vm::compile(entry, modules, &root, None, None, || loader(&producer))?,
            Vec::new(),
        )
    };
    if automatic && !composer && !modules.is_empty() {
        storage = Storage::Automatic(crate::project::explicit_priorities(entry, &app)?);
    }
    let assets = if let Some(assets) = laravel_assets {
        assets
    } else if let (Some(name), Some(dir)) = (&document_root, public) {
        let prefix = format!("{name}/");
        web::Assets::collect(dir, &root, &prefix, app.modules.keys(), &mut resources)?
    } else if server_build {
        web::Assets::discover(entry, &root, &app, &mut resources)?
    } else {
        web::Assets::default()
    };
    if let Storage::Selected(names) = &storage
        && let Some(missing) = names.keys().find(|name| !app.modules.contains_key(*name))
    {
        return Err(format!("unknown module in trace: {missing}").into());
    }
    let initial = if budget.is_some() {
        &Storage::Compressed
    } else {
        &storage
    };
    let layout = images(&root, &app, &resources, initial, web.then_some(&assets))?;
    let mut ini = fs::File::create(root.join("settings.h"))?;
    for pair in settings {
        writeln!(ini, r#""-d", "{pair}","#)?;
    }
    fs::write(root.join("embedded.c"), include_str!("embedded.c"))?;
    let destination = output
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let destination = destination.canonicalize()?;
    let mut cc = Command::new("cc");
    if laravel {
        fs::write(
            root.join("laravel.h"),
            include_str!("embedded/web/laravel.h"),
        )?;
        cc.arg("-DPHPC_LARAVEL=1");
    }
    if let Some(name) = document_root {
        cc.arg(format!(r#"-DPHPC_DOCUMENT_ROOT="/__phpc__/{name}""#));
    }
    if let Some(host) = web_host {
        web::link(&mut cc, &root, host)?;
    }
    if auto {
        cc.arg("selected.o");
    }
    cc.args(["-O2", "-DPHPC_EMBEDDED=1"])
        .arg(if cfg!(target_os = "macos") {
            "-Wl,-dead_strip"
        } else {
            "-Wl,--gc-sections"
        })
        .arg(format!(r#"-DPHPC_ENTRY="{}""#, app.entry))
        .arg(format!(r#"-DPHPC_ID="{}""#, app.system_id))
        .args(crate::backend::includes()?)
        .args(["native.c", "embedded.c", "images.s"]);
    if let Some(server) = server {
        cc.arg(server);
        #[cfg(target_os = "linux")]
        cc.args(["-lrt", "-lutil"]);
    }
    extensions::link(&mut cc, &runtime)?;
    let link = || -> Result<tempfile::TempPath> {
        let pending = tempfile::NamedTempFile::new_in(&destination)?.into_temp_path();
        if !crate::backend::run_cc(
            Command::new(cc.get_program())
                .current_dir(&root)
                .args(cc.get_args())
                .arg("-o")
                .arg(&pending),
        )? {
            return Err("cannot link embedded executable".into());
        }
        Ok(pending)
    };
    let baseline = link()?;
    let mut stored: u64 = layout.iter().map(|image| image.stored as u64).sum();
    let pending = if let Some(limit) = budget {
        fs::rename(root.join("images.bin"), root.join("packed.bin"))?;
        let plan = budget::fit(limit, baseline, &layout, &storage, |names| {
            budget::repack(&root, &app, web, &layout, names)?;
            link()
        })?;
        stored += plan.growth;
        println!(
            "Module budget: selected {} of {} candidates, executable {} of {limit} bytes",
            plan.selected,
            plan.candidates,
            plan.output.metadata()?.len()
        );
        plan.output
    } else {
        baseline
    };
    println!(
        "{} VM modules, {} resources ({stored} bytes stored)",
        app.modules.len(),
        resources.len()
    );
    pending.persist_noclobber(output)?;
    if server_build {
        println!("Built web executable {}", output.display());
    } else {
        println!("Built embedded executable {}", output.display());
    }
    Ok(())
}

#[test]
fn trace_only_changes_storage_of_selected_images() {
    // Exercise the writer even on hosts without a linked PHP toolchain.
    let scratch = tempfile::tempdir().unwrap();
    let root = scratch.path();
    let cache = root.join("id/__phpc__");
    fs::create_dir_all(&cache).unwrap();
    fs::create_dir(root.join("app")).unwrap();
    let (a, b, resource) = ([1; 512], [2; 512], [3; 512]);
    fs::write(cache.join("a.php.bin"), a).unwrap();
    fs::write(cache.join("b.php.bin"), b).unwrap();
    fs::write(root.join("app/data"), resource).unwrap();
    let app = vm::Compiled {
        system_id: "id".into(),
        entry: "a.php".into(),
        modules: [("a.php".into(), digest(&a)), ("b.php".into(), digest(&b))].into(),
    };
    let trace = root.join("trace");
    fs::write(&trace, "phpc_vm b.php\n").unwrap();
    let packed_a = crate::packaging::compress(&a).unwrap().unwrap();
    let packed_b = crate::packaging::compress(&b).unwrap().unwrap();
    for (mode, first, second) in [
        (
            Storage::Compressed,
            packed_a.as_slice(),
            packed_b.as_slice(),
        ),
        (
            Storage::Selected(read_trace(&trace).unwrap()),
            &packed_a,
            &b,
        ),
        (Storage::Raw, &a, &b),
    ] {
        images(root, &app, &["data".into()], &mode, None).unwrap();
        assert_eq!(
            fs::read(root.join("images.bin")).unwrap(),
            [first, second, &resource].concat()
        );
    }
}

#[test]
fn embedded_settings_accept_only_bounded_numeric_values() {
    for limit in ["16M", "256m", "16777216", "268435456"] {
        assert!(valid_setting("memory_limit", limit));
    }
    for limit in [
        "0",
        "-1",
        "257M",
        "268435457",
        "1G",
        "1MM",
        "01M",
        "1M\n",
        "1M\"",
    ] {
        assert!(!valid_setting("memory_limit", limit));
    }
    assert!(valid_setting("precision", "-1"));
    assert!(!valid_setting("precision", "16M"));
    assert!(!valid_setting("zend.assertions", "2"));
    for key in [
        "zend.enable_gc",
        "assert.exception",
        "zend.exception_ignore_args",
    ] {
        assert!(valid_setting(key, "0"));
        assert!(valid_setting(key, "1"));
        assert!(!valid_setting(key, "-1"));
        assert!(!valid_setting(key, "2"));
    }
    assert!(valid_setting(
        "zend.exception_string_param_max_len",
        "1000000"
    ));
    assert!(!valid_setting(
        "zend.exception_string_param_max_len",
        "1000001"
    ));
    assert!(valid_setting("error_reporting", "-1"));
    assert!(!valid_setting("error_reporting", "E_ALL"));
    assert!(!valid_setting("error_reporting", "2147483648"));
    assert!(!valid_setting("extension", "1"));
}

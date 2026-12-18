//! Call counts can remove entry wrappers only after the normal analysis.
use crate::frontend::{self, Candidates, Unit};
use crate::{Result, backend, digest, php_exit, read_source, vm};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use std::env;
use std::ffi::OsString;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode};
use std::sync::OnceLock;

const MAX_BYTES: usize = 1024 * 1024;
const MAX_ENTRIES: usize = 4096;

#[derive(Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Profile {
    format: u32,
    embedded: bool,
    compiler_sha256: String,
    php: String,
    cost_model: bool,
    pub files: Vec<File>,
}

#[derive(Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct File {
    module: String,
    path_sha256: String,
    source_sha256: String,
    pub entries: Vec<Entry>,
}

#[derive(Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Entry {
    function: String,
    line: usize,
    pub calls: u32,
}

impl File {
    pub fn report(&self, index: usize, emit: bool, reason: &str) {
        let entry = &self.entries[index];
        eprintln!(
            "{}",
            serde_json::json!({
                "module": self.module, "function": entry.function, "line": entry.line,
                "calls": entry.calls, "emit": emit, "reason": reason,
            })
        );
    }
}

struct Inputs {
    embedded: bool,
    // Same order as vm::compile: entry first, then sorted relative names.
    paths: Vec<(String, PathBuf)>,
}

impl Inputs {
    fn new(embedded: bool, entry: &Path, modules: &[OsString]) -> Result<Self> {
        if modules.len() >= 64 || (!embedded && !modules.is_empty()) {
            return Err(
                "profile requires a single file or up to 64 explicit embedded files".into(),
            );
        }
        let name = entry
            .file_name()
            .and_then(|n| n.to_str())
            .ok_or("invalid profile entry")?;
        if embedded {
            vm::module_name(name, false)?;
        }
        let mut paths = vec![(name.to_owned(), entry.canonicalize()?)];
        let base = entry.parent().ok_or("missing entry directory")?;
        let mut seen = BTreeSet::from([paths[0].1.clone()]);
        for module in modules {
            let name = vm::module_name(module.to_str().ok_or("invalid module")?, true)?;
            let path = base.join(name).canonicalize()?;
            if !seen.insert(path.clone()) {
                return Err("duplicate profile source".into());
            }
            paths.push((name.to_owned(), path));
        }
        paths[1..].sort();
        Ok(Self { embedded, paths })
    }

    fn describe<'a>(
        &self,
        units: impl Iterator<Item = (&'a str, &'a Unit)>,
        candidates: &[Candidates],
    ) -> Result<Profile> {
        if self.paths.len() != candidates.len()
            || candidates.iter().map(|c| c.kernels.len()).sum::<usize>() > MAX_ENTRIES
        {
            return Err("profile source mismatch or too many candidates".into());
        }
        let mut files = Vec::new();
        for (((module, path), (name, unit)), file) in self.paths.iter().zip(units).zip(candidates) {
            if self.paths.len() > 1 && module != name {
                return Err("profile module order mismatch".into());
            }
            let mut entries = Vec::new();
            for kernel in &file.kernels {
                if kernel.name.len() > 512 {
                    return Err("profile function name too long".into());
                }
                entries.push(Entry {
                    function: kernel.name.clone(),
                    line: kernel.line,
                    calls: 0,
                });
            }
            files.push(File {
                module: module.clone(),
                path_sha256: digest(path.as_os_str().as_encoded_bytes()),
                source_sha256: digest(unit.source.as_bytes()),
                entries,
            });
        }
        let runtime = Command::new("php")
            .args([
                "-n",
                "-r",
                r#"
if (PHP_ZTS || PHP_SAPI !== 'cli') exit(1);
echo PHP_VERSION, ':', hash_file('sha256', PHP_BINARY);
"#,
            ])
            .output()?;
        if !runtime.status.success() || !runtime.stderr.is_empty() {
            return Err("profiling requires a non-thread-safe PHP CLI".into());
        }
        let php = String::from_utf8(runtime.stdout)?;
        let config = Command::new("php-config").arg("--version").output()?;
        if !config.status.success()
            || php.split_once(':').map(|(version, _)| version)
                != Some(std::str::from_utf8(&config.stdout)?.trim())
        {
            return Err("profile requires php-config matching the PHP CLI".into());
        }
        Ok(Profile {
            format: 1,
            embedded: self.embedded,
            compiler_sha256: digest(&fs::read(env::current_exe()?)?),
            php,
            cost_model: frontend::cost_model(),
            files,
        })
    }
}

// One build per CLI process. Only explicit build flags install a request.
// The embedded toolchain re-execs with the original argv before lowering.
static BUILD: OnceLock<(Inputs, Profile)> = OnceLock::new();

pub fn request(path: &Path, embedded: bool, entry: &Path, modules: &[OsString]) -> Result<()> {
    let inputs = Inputs::new(embedded, entry, modules)?;
    let mut bytes = Vec::new();
    fs::File::open(path)?
        .take(MAX_BYTES as u64 + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() > MAX_BYTES {
        return Err("profile exceeds 1 MiB".into());
    }
    let profile = serde_json::from_slice(&bytes).map_err(|e| format!("invalid profile: {e}"))?;
    BUILD
        .set((inputs, profile))
        .map_err(|_| "duplicate profile option".into())
}

pub fn validate<'a>(
    units: impl Iterator<Item = (&'a str, &'a Unit)>,
    candidates: &[Candidates],
    namespace: &mut String,
) -> Result<Option<&'static Profile>> {
    let Some((inputs, profile)) = BUILD.get() else {
        return Ok(None);
    };
    let mut expected = inputs.describe(units, candidates)?;
    // Only counts are supplied by the workload. Check the entire ordered
    // declaration list including cold entries, before consulting any count.
    for (file, observed) in expected.files.iter_mut().zip(&profile.files) {
        for (entry, sample) in file.entries.iter_mut().zip(&observed.entries) {
            entry.calls = sample.calls;
        }
    }
    if &expected != profile {
        return Err(
            "profile does not match the format, sources, candidates, compiler or runtime settings"
                .into(),
        );
    }
    // A different compact wrapper order must not bind to a stale extension.
    *namespace = format!("Phpc_{}", digest(&serde_json::to_vec(profile)?));
    Ok(Some(profile))
}

fn literal(bytes: &[u8]) -> String {
    use std::fmt::Write;
    let mut text = String::from("\"");
    for b in bytes {
        write!(text, "\\x{b:02x}").unwrap();
    }
    text.push('"');
    text
}

fn observer(root: &Path, inputs: &Inputs, profile: &Profile) -> Result<()> {
    let mut header = fs::File::create(root.join("candidates.h"))?;
    writeln!(
        header,
        "static const char *counts_path = {};",
        literal(root.join("counts").as_os_str().as_encoded_bytes())
    )?;
    for (i, (_, path)) in inputs.paths.iter().enumerate() {
        writeln!(
            header,
            "static const char file_{i}[] = {};",
            literal(path.as_os_str().as_encoded_bytes())
        )?;
    }
    writeln!(header, "static candidate candidates[] = {{")?;
    for (i, file) in profile.files.iter().enumerate() {
        for entry in &file.entries {
            let (scope, name) = entry
                .function
                .split_once("::")
                .unwrap_or(("", &entry.function));
            writeln!(
                header,
                "{{file_{i}, {}, {}, {}, 0}},",
                literal(scope.as_bytes()),
                literal(name.as_bytes()),
                entry.line
            )?;
        }
    }
    writeln!(header, "{{0}} }};")?;
    fs::write(root.join("native.c"), include_str!("profile.c"))?;
    backend::compile_extension(root, backend::Target::Reusable)
}

fn sdk_path() -> Result<()> {
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        let bin = PathBuf::from(env::var_os("PHPC_EMBED_RUNTIME").ok_or("set PHPC_EMBED_RUNTIME")?)
            .canonicalize()?
            .join("bin");
        let path = env::var_os("PATH").unwrap_or_default();
        if !bin.join("php").is_file() || !bin.join("php-config").is_file() {
            return Err("invalid embedded profile toolchain".into());
        }
        if env::split_paths(&path).next().as_ref() != Some(&bin) {
            let path = env::join_paths(std::iter::once(bin).chain(env::split_paths(&path)))?;
            return Err(Command::new(env::current_exe()?)
                .args(env::args_os().skip(1))
                .env("PATH", path)
                .exec()
                .into());
        }
    }
    Ok(())
}

pub fn collect(embedded: bool, entry: &Path, out: &Path, rest: &[OsString]) -> Result<ExitCode> {
    if embedded {
        sdk_path()?;
    }
    if out.try_exists()? {
        return Err("profile output already exists".into());
    }
    let split = rest.iter().position(|s| s == "--").unwrap_or(rest.len());
    let inputs = Inputs::new(embedded, entry, &rest[..split])?;
    let run = |cmd: &mut Command| -> Result<ExitCode> {
        Ok(php_exit(
            cmd.arg("-f")
                .arg(entry)
                .arg("--")
                .args(rest.get(split + 1..).unwrap_or_default())
                .status()?,
        ))
    };
    let mut php = Command::new("php");
    php.arg("-n");
    let mut units = Vec::new();
    for (_, path) in &inputs.paths {
        let Some(unit) = frontend::parse_for_run(read_source(path)?)? else {
            // Let the real CLI report syntax errors at their original location.
            let status = run(&mut php)?;
            if status == ExitCode::SUCCESS {
                return Err("cannot profile an invalid module".into());
            }
            return Ok(status);
        };
        units.push(unit);
    }
    let candidates = if units.len() == 1 {
        vec![units[0].candidates(false)]
    } else {
        frontend::linked(units.iter(), false)
    };
    let mut profile = inputs.describe(
        inputs
            .paths
            .iter()
            .map(|(name, _)| name.as_str())
            .zip(&units),
        &candidates,
    )?;
    if serde_json::to_vec_pretty(&profile)?.len() > MAX_BYTES {
        return Err("profile exceeds 1 MiB".into());
    }
    let scratch = tempfile::tempdir()?;
    let root = scratch.path().canonicalize()?;
    observer(&root, &inputs, &profile)?;
    let status = run(php
        .arg("-d")
        .arg(format!("extension={}", root.join("native.so").display())))?;
    if status != ExitCode::SUCCESS {
        return Ok(status);
    }
    let mut data = String::new();
    fs::File::open(root.join("counts"))
        .map_err(|_| "profile observer failed or counters overflowed")?
        .take((MAX_ENTRIES * 11 + 6) as u64)
        .read_to_string(&mut data)?;
    let mut counts = data
        .strip_suffix("done\n")
        .ok_or("incomplete profile")?
        .lines();
    for ((_, path), file) in inputs.paths.iter().zip(&mut profile.files) {
        if digest(&fs::read(path)?) != file.source_sha256 {
            return Err("source changed during profiling".into());
        }
        for entry in &mut file.entries {
            entry.calls = counts.next().ok_or("missing profile counters")?.parse()?;
        }
    }
    let bytes = serde_json::to_vec_pretty(&profile)?;
    if counts.next().is_some() || bytes.len() > MAX_BYTES {
        return Err("unexpected counters or profile exceeds 1 MiB".into());
    }
    let dir = out
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let mut temp = tempfile::NamedTempFile::new_in(dir)?;
    temp.write_all(&bytes)?;
    temp.persist_noclobber(out)?;
    Ok(status)
}

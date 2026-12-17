// Compiled separately with the application's generated payload.rs.
mod launch;
use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::hash::{BuildHasher, Hasher};
use std::io::{self, Read};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, PermissionsExt};
use std::os::unix::process::ExitStatusExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

type FileData = (&'static str, &'static [u8]);
include!("payload.rs");
const NATIVE: &[FileData] = &[("native.so", include_bytes!("native.so"))];

struct Scratch(PathBuf);

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn scratch(parent: &Path) -> io::Result<Scratch> {
    let nonce = std::collections::hash_map::RandomState::new()
        .build_hasher()
        .finish();
    let dir = parent.join(format!("phpc-{}-{nonce:016x}", std::process::id()));
    fs::DirBuilder::new().mode(0o700).create(&dir)?;
    Ok(Scratch(dir))
}

fn unpack(root: &Path, files: &[FileData]) -> io::Result<()> {
    for &(name, bytes) in files {
        let path = root.join(name);
        fs::create_dir_all(path.parent().unwrap())?;
        fs::write(&path, bytes)?;
        if name == "php" {
            fs::set_permissions(path, fs::Permissions::from_mode(0o700))?;
        }
    }
    Ok(())
}

// The runtime is large and identical across applications. Trust only a private
// cache with exactly the files and bytes embedded in this executable.
fn matches_cache(dir: &Path, owner: u32, files: &[FileData]) -> io::Result<bool> {
    // Check parents before opening any children. Directory counts catch
    // injected files that discovery-based autoloaders might otherwise run.
    let mut directories = BTreeMap::new();
    directories.insert(Path::new(""), 0usize);
    for &(name, _) in files {
        let mut path = Path::new(name);
        while let Some(parent) = path.parent() {
            if let Some(count) = directories.get_mut(parent) {
                *count += 1;
                break;
            }
            directories.insert(parent, 1);
            path = parent;
        }
    }
    for (relative, count) in directories {
        let path = if relative.as_os_str().is_empty() {
            dir.to_owned()
        } else {
            dir.join(relative)
        };
        let meta = fs::symlink_metadata(&path)?;
        let mask = if relative.as_os_str().is_empty() {
            0o077
        } else {
            0o022
        };
        if !meta.is_dir()
            || meta.uid() != owner
            || meta.mode() & mask != 0
            || fs::read_dir(path)?.count() != count
        {
            return Ok(false);
        }
    }
    // Keep small caches serial. Large Composer trees benefit from concurrent
    // reads, but more than four workers added contention on macOS.
    let workers = (files.len() / 512).min(4);
    if workers < 2 {
        return matches_files(dir, owner, files);
    }
    let batch_size = files.len().div_ceil(workers);
    let (first, rest) = files.split_at(batch_size);
    std::thread::scope(|scope| {
        let mut handles = Vec::new();
        let mut valid = true;
        for batch in rest.chunks(batch_size) {
            let check = move || matches_files(dir, owner, batch);
            match std::thread::Builder::new().spawn_scoped(scope, check) {
                Ok(handle) => handles.push(handle),
                Err(_) => valid &= check()?,
            }
        }
        valid &= matches_files(dir, owner, first)?;
        for handle in handles {
            valid &= handle.join().unwrap()?;
        }
        Ok(valid)
    })
}

fn matches_files(dir: &Path, owner: u32, files: &[FileData]) -> io::Result<bool> {
    let mut buffer = vec![0; 128 * 1024];
    for &(name, bytes) in files {
        let path = dir.join(name);
        if !matches_file(&path, owner, bytes, name == "php", &mut buffer)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn matches_file(
    path: &Path,
    owner: u32,
    bytes: &[u8],
    executable: bool,
    buffer: &mut [u8],
) -> io::Result<bool> {
    let file = fs::symlink_metadata(path)?;
    if !file.is_file()
        || file.uid() != owner
        || file.mode() & 0o022 != 0
        || file.len() != bytes.len() as u64
        || (executable && file.mode() & 0o100 == 0)
    {
        return Ok(false);
    }
    let mut input = fs::File::open(path)?;
    for chunk in bytes.chunks(buffer.len()) {
        input.read_exact(&mut buffer[..chunk.len()])?;
        if &buffer[..chunk.len()] != chunk {
            return Ok(false);
        }
    }
    Ok(true)
}

// Only a subset of the archive has been requested so far. Check every
// existing directory and module before letting OPcache read that subset.
// The index and expected bytes come from the executable, never this cache.
fn module_cache(parent: &Path, owner: u32, id: &str) -> io::Result<(PathBuf, fs::File)> {
    let dir = parent.join(PROJECT_CACHE.replace("phpc-project-", "phpc-modules-"));
    if let Err(e) = fs::DirBuilder::new().mode(0o700).create(&dir)
        && e.kind() != io::ErrorKind::AlreadyExists
    {
        return Err(e);
    }
    let invalid = || io::Error::other("invalid module cache");
    let meta = fs::symlink_metadata(&dir)?;
    if !meta.is_dir() || meta.uid() != owner || meta.mode() & 0o077 != 0 {
        return Err(invalid());
    }
    // Hold through child exit. A concurrent invocation uses its own scratch.
    let lock = fs::File::open(&dir)?;
    lock.try_lock().map_err(|_| invalid())?;
    let embedded = |file| APP.iter().find(|f| f.0 == file).unwrap().1;
    let data = embedded("modules.bin");
    let mut expected = BTreeMap::new();
    for line in std::str::from_utf8(embedded("modules.idx"))
        .unwrap()
        .lines()
    {
        let mut fields = line.split(' ');
        let offset: usize = fields.next().unwrap().parse().unwrap();
        let size: usize = fields.next().unwrap().parse().unwrap();
        let name = fields.next().unwrap();
        expected.insert(
            format!("{id}/__phpc__/{name}.bin"),
            &data[offset..offset + size],
        );
    }
    let mut dirs = vec![dir.clone()];
    let mut buffer = vec![0; 128 * 1024];
    while let Some(subdir) = dirs.pop() {
        for entry in fs::read_dir(subdir)? {
            let path = entry?.path();
            let relative = path
                .strip_prefix(&dir)
                .unwrap()
                .to_str()
                .ok_or_else(invalid)?;
            if let Some(bytes) = expected.get(relative) {
                if !matches_file(&path, owner, bytes, false, &mut buffer)? {
                    return Err(invalid());
                }
            } else {
                let prefix = format!("{relative}/");
                let meta = fs::symlink_metadata(&path)?;
                if !meta.is_dir()
                    || meta.uid() != owner
                    || meta.mode() & 0o022 != 0
                    || !expected
                        .range(prefix.clone()..)
                        .next()
                        .is_some_and(|(key, _)| key.starts_with(&prefix))
                {
                    return Err(invalid());
                }
                dirs.push(path);
            }
        }
    }
    Ok((dir, lock))
}

fn cached(parent: &Path, work: &Path, key: &str, files: &[FileData]) -> io::Result<PathBuf> {
    let cache = parent.join(key);
    if matches_cache(&cache, fs::metadata(work)?.uid(), files).unwrap_or(false) {
        return Ok(cache);
    }
    let fresh = work.join(key);
    fs::DirBuilder::new().mode(0o700).create(&fresh)?;
    unpack(&fresh, files)?;
    // A concurrent first launch or damaged existing cache is harmless.
    // Run our private copy if we cannot publish this complete directory.
    match fs::rename(&fresh, &cache) {
        Ok(()) => Ok(cache),
        Err(_) => Ok(fresh),
    }
}

fn run() -> io::Result<ExitCode> {
    let started = std::time::Instant::now();
    let parent = env::temp_dir().canonicalize()?;
    let work = scratch(&parent)?;
    let dir = cached(&parent, &work.0, RUNTIME_CACHE, RUNTIME)?;
    let native = cached(&parent, &work.0, NATIVE_CACHE, NATIVE)?;
    let runtime_ready = started.elapsed();
    let modules = if PROJECT_VM {
        module_cache(&parent, fs::metadata(&work.0)?.uid(), ID.unwrap()).ok()
    } else {
        None
    };
    let mut php = if let Some(id) = ID {
        let mut cmd = launch::loader(
            &dir.join("php"),
            &dir.join("opcache.so"),
            modules.as_ref().map_or(&work.0, |(path, _lock)| path),
            &native.join("native.so"),
        );
        cmd.arg("-d")
            .arg(format!("extension_dir={}", dir.display()));
        if PROJECT_VM {
            let project = cached(&parent, &work.0, PROJECT_CACHE, APP)?;
            cmd.arg("-d")
                .arg(format!("phpc.system_id={id}"))
                .arg("-d")
                .arg(format!("phpc.project={}", project.display()))
                .arg("-f")
                .arg(project.join("app").join(ENTRY))
                .arg("--");
            cmd
        } else {
            unpack(&work.0, APP)?;
            launch::application(cmd, &work.0, id, ENTRY)?
        }
    } else {
        // Composer and framework code use real stat, glob and file reads.
        let project = cached(&parent, &work.0, PROJECT_CACHE, APP)?;
        let mut cmd = std::process::Command::new(dir.join("php"));
        cmd.args(["-n", "-d"])
            .arg(format!("extension_dir={}", dir.display()))
            .arg("-d")
            .arg(format!("extension={}", native.join("native.so").display()))
            .arg("-f")
            .arg(project.join("app").join(ENTRY))
            .arg("--");
        cmd
    };
    // Homebrew PHP includes Net-SNMP, whose default MIB directory is on
    // the build machine. Keep explicitly configured MIBs available.
    if env::var_os("MIBS").is_none() {
        php.env("MIBS", "");
    }
    let app_ready = started.elapsed();
    let status = php.args(env::args_os().skip(1)).status()?;
    if env::var_os("PHPC_STARTUP_TRACE").is_some() {
        eprintln!(
            "phpc_startup runtime_us={} application_us={} child_us={}",
            runtime_ready.as_micros(),
            (app_ready - runtime_ready).as_micros(),
            (started.elapsed() - app_ready).as_micros()
        );
    }
    Ok(ExitCode::from(
        status
            .code()
            .unwrap_or_else(|| 128 + status.signal().unwrap_or(1)) as u8,
    ))
}

fn main() -> ExitCode {
    run().unwrap_or_else(|e| {
        eprintln!("phpc launcher: {e}");
        ExitCode::FAILURE
    })
}

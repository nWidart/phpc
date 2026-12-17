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
        let file = fs::symlink_metadata(&path)?;
        if !file.is_file()
            || file.uid() != owner
            || file.mode() & 0o022 != 0
            || file.len() != bytes.len() as u64
            || (name == "php" && file.mode() & 0o100 == 0)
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
    }
    Ok(true)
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
    let parent = env::temp_dir().canonicalize()?;
    let work = scratch(&parent)?;
    let dir = cached(&parent, &work.0, RUNTIME_CACHE, RUNTIME)?;
    let native = cached(&parent, &work.0, NATIVE_CACHE, NATIVE)?;
    let mut php = if let Some(id) = ID {
        unpack(&work.0, APP)?;
        let mut cmd = launch::loader(
            &dir.join("php"),
            &dir.join("opcache.so"),
            &work.0,
            &native.join("native.so"),
        );
        cmd.arg("-d")
            .arg(format!("extension_dir={}", dir.display()));
        launch::application(cmd, &work.0, id, ENTRY)?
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
    let status = php.args(env::args_os().skip(1)).status()?;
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

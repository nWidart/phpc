// Compiled separately with the application's generated payload.rs.
mod launch;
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
    let meta = fs::symlink_metadata(dir)?;
    if !meta.is_dir()
        || meta.uid() != owner
        || meta.mode() & 0o077 != 0
        || fs::read_dir(dir)?.count() != files.len()
    {
        return Ok(false);
    }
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
    unpack(&work.0, APP)?;
    let mut php = launch::loader(
        &dir.join("php"),
        &dir.join("opcache.so"),
        &work.0,
        &native.join("native.so"),
    );
    php.arg("-d")
        .arg(format!("extension_dir={}", dir.display()));
    // Homebrew PHP includes Net-SNMP, whose default MIB directory is on
    // the build machine. Keep explicitly configured MIBs available.
    if env::var_os("MIBS").is_none() {
        php.env("MIBS", "");
    }
    let status = launch::application(php, &work.0, ID, ENTRY)?
        .args(env::args_os().skip(1))
        .status()?;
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

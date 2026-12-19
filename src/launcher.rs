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

// Raw entries are checked byte for byte. Compressed entries and warmed
// OPcache files are checked against the original length and embedded SHA-256.
type Fingerprint = (usize, &'static [u8]);
type FileData = (&'static str, &'static [u8], Option<Fingerprint>);

#[link(name = "z")]
unsafe extern "C" {
    fn uncompress(dest: *mut u8, size: *mut usize, input: *const u8, len: usize) -> i32;
}
unsafe extern "C" {
    fn CC_SHA256(input: *const u8, len: u32, digest: *mut u8) -> *mut u8;
}

fn verified_block(bytes: &[u8], digest: &[u8]) -> bool {
    let Ok(len) = u32::try_from(bytes.len()) else {
        return false;
    };
    let mut actual = [0; 32];
    // SAFETY: macOS CommonCrypto reads len bytes and writes a 32-byte digest.
    let result = unsafe { CC_SHA256(bytes.as_ptr(), len, actual.as_mut_ptr()) };
    !result.is_null() && actual == digest
}

fn decode(input: &[u8], (size, digest): Fingerprint) -> io::Result<Vec<u8>> {
    let mut bytes = vec![0; size];
    let mut len = size;
    // SAFETY: the two buffers are disjoint, and the lengths are their
    // actual capacities. macOS zlib uses unsigned long for both sizes.
    let rc = unsafe { uncompress(bytes.as_mut_ptr(), &mut len, input.as_ptr(), input.len()) };
    if rc != 0
        || len != size
        || digest.len() != size.div_ceil(BLOCK) * 32
        || !bytes
            .chunks(BLOCK)
            .zip(digest.chunks_exact(32))
            .all(|(block, hash)| verified_block(block, hash))
    {
        return Err(io::Error::other("invalid compressed payload"));
    }
    Ok(bytes)
}

include!("payload.rs");
const NATIVE: &[FileData] = &[("native.so", include_bytes!("native.so"), None)];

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

fn unpack_runtime(root: &Path) -> io::Result<()> {
    // Decode the large CLI alongside its libraries. All runtime names are
    // distinct, flat files. Publish only after both writes have succeeded.
    // Shared extensions may sort after php in the generated table.
    let (libraries, cli_files) = RUNTIME.split_at(RUNTIME.partition_point(|f| f.0 < "php"));
    std::thread::scope(|scope| {
        let cli = || unpack(root, cli_files);
        let Ok(worker) = std::thread::Builder::new().spawn_scoped(scope, cli) else {
            return unpack(root, RUNTIME);
        };
        let result = unpack(root, libraries);
        worker.join().unwrap()?;
        result
    })
}

fn unpack(root: &Path, files: &[FileData]) -> io::Result<()> {
    for &(name, bytes, original) in files {
        let path = root.join(name);
        fs::create_dir_all(path.parent().unwrap())?;
        if let Some(info) = original {
            fs::write(&path, decode(bytes, info)?)?;
        } else {
            fs::write(&path, bytes)?;
        }
        if name == "php" {
            fs::set_permissions(path, fs::Permissions::from_mode(0o700))?;
        }
    }
    Ok(())
}

// Identifies one unchanged file: device, inode, size and status change time.
// Writing, truncating, renaming or relinking a file, or changing its mode,
// owner or extended attributes, sets its change time to the current clock.
// Only root can set the clock back or choose a change time.
#[derive(Clone, Copy, PartialEq, Eq)]
struct Stamp([i64; 5]);

fn stamp(meta: &fs::Metadata) -> Stamp {
    Stamp([
        meta.dev() as i64,
        meta.ino() as i64,
        meta.size() as i64,
        meta.ctime(),
        meta.ctime_nsec(),
    ])
}

type Seal = BTreeMap<String, Stamp>;
type Stamps = Vec<(String, Stamp)>;

// A seal lists the files whose bytes a launcher fully checked against the
// embedded digests, by stamp. A file whose current stamp still matches
// skips rereading. Anything else is read and checked in full. The seal is
// a private sibling of its cache. Only the owner can write either, and the
// launcher never isolates the cache from its owner's own processes.
fn read_seal(cache: &Path, owner: u32) -> Seal {
    let path = cache.with_extension("seal");
    let private =
        |meta: &fs::Metadata| meta.is_file() && meta.uid() == owner && meta.mode() & 0o077 == 0;
    let mut data = Vec::new();
    let Ok(link) = fs::symlink_metadata(&path) else {
        return Seal::new();
    };
    let Ok(mut file) = fs::File::open(&path) else {
        return Seal::new();
    };
    // Refuse a seal replaced between the two lookups, including a symlink.
    match file.metadata() {
        Ok(meta) if private(&link) && private(&meta) && stamp(&meta) == stamp(&link) => {}
        _ => return Seal::new(),
    }
    if file.read_to_end(&mut data).is_err() {
        return Seal::new();
    }
    let mut seal = Seal::new();
    for record in data.split(|&b| b == 0).filter(|r| !r.is_empty()) {
        let Ok(record) = std::str::from_utf8(record) else {
            return Seal::new();
        };
        let mut fields = record.splitn(6, ' ');
        let mut values = [0i64; 5];
        for value in &mut values {
            match fields.next().and_then(|f| f.parse().ok()) {
                Some(v) => *value = v,
                None => return Seal::new(),
            }
        }
        let Some(name) = fields.next() else {
            return Seal::new();
        };
        seal.insert(name.to_owned(), Stamp(values));
    }
    seal
}

// Replace the seal by rename so readers never see a partial list. Failure
// only costs a full check on the next launch.
fn write_seal(cache: &Path, seal: &Seal, stamps: &Stamps) {
    use std::io::Write;
    use std::os::unix::fs::OpenOptionsExt;
    if stamps.len() == seal.len() && stamps.iter().all(|(name, s)| seal.get(name) == Some(s)) {
        return;
    }
    let mut data = Vec::new();
    for (name, Stamp(v)) in stamps {
        let _ = write!(
            data,
            "{} {} {} {} {} {name}\0",
            v[0], v[1], v[2], v[3], v[4]
        );
    }
    let nonce = std::collections::hash_map::RandomState::new()
        .build_hasher()
        .finish();
    let temporary = cache.with_extension(format!("seal-{}-{nonce:016x}", std::process::id()));
    let written = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&temporary)
        .and_then(|mut file| file.write_all(&data));
    if written.is_err() || fs::rename(&temporary, cache.with_extension("seal")).is_err() {
        let _ = fs::remove_file(&temporary);
    }
}

// The runtime is large and identical across applications. Trust only a private
// cache with exactly the files and bytes embedded in this executable.
fn matches_cache(dir: &Path, owner: u32, files: &[FileData]) -> io::Result<bool> {
    // Check parents before opening any children. Directory counts catch
    // injected files that discovery-based autoloaders might otherwise run.
    let mut directories = BTreeMap::new();
    directories.insert(Path::new(""), 0usize);
    for &(name, _, _) in files {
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
    let directories: Vec<_> = directories.into_iter().collect();
    let seal = read_seal(dir, owner);
    let seal = &seal;
    let size = directories
        .len()
        .div_ceil(directories.len().div_ceil(64).min(4));
    let Some(mut stamps) = in_parallel(&directories, size, |batch| {
        matches_directories(dir, owner, batch, seal)
    })?
    else {
        return Ok(false);
    };
    // Split large trees across at most four workers. Check the runtime's
    // large CLI binary (last in sorted order) separately from its libraries.
    let size = if files.last().is_some_and(|f| f.0 == "php") && files.len() > 1 {
        files.len() - 1
    } else {
        files.len().div_ceil(files.len().div_ceil(512).clamp(1, 4))
    };
    let Some(found) = in_parallel(files, size, |batch| matches_files(dir, owner, batch, seal))?
    else {
        return Ok(false);
    };
    stamps.extend(found);
    write_seal(dir, seal, &stamps);
    Ok(true)
}

// Check batches of items on scoped workers. When workers are unavailable the
// same checks run on the calling thread.
fn in_parallel<T: Sync>(
    items: &[T],
    size: usize,
    check: impl Fn(&[T]) -> io::Result<Option<Stamps>> + Sync,
) -> io::Result<Option<Stamps>> {
    if items.len() <= size {
        return check(items);
    }
    let (first, rest) = items.split_at(size);
    let check = &check;
    std::thread::scope(|scope| {
        let mut handles = Vec::new();
        let mut results = Vec::new();
        for batch in rest.chunks(size) {
            match std::thread::Builder::new().spawn_scoped(scope, move || check(batch)) {
                Ok(handle) => handles.push(handle),
                Err(_) => results.push(check(batch)?),
            }
        }
        results.push(check(first)?);
        for handle in handles {
            results.push(handle.join().unwrap()?);
        }
        Ok(results.into_iter().try_fold(Vec::new(), |mut all, batch| {
            all.extend(batch?);
            Some(all)
        }))
    })
}

// A directory's change time also moves when an entry is added, removed or
// renamed. A sealed, unchanged directory keeps its checked entry count.
fn matches_directories(
    dir: &Path,
    owner: u32,
    directories: &[(&Path, usize)],
    seal: &Seal,
) -> io::Result<Option<Stamps>> {
    let mut stamps = Vec::with_capacity(directories.len());
    for &(relative, count) in directories {
        let root = relative.as_os_str().is_empty();
        let path = if root {
            dir.to_owned()
        } else {
            dir.join(relative)
        };
        let meta = fs::symlink_metadata(&path)?;
        let mask = if root { 0o077 } else { 0o022 };
        if !meta.is_dir() || meta.uid() != owner || meta.mode() & mask != 0 {
            return Ok(None);
        }
        // File names never end with a slash, so directory keys stay distinct.
        let key = format!("{}/", relative.to_str().unwrap());
        let found = stamp(&meta);
        if seal.get(&key) != Some(&found) && fs::read_dir(path)?.count() != count {
            return Ok(None);
        }
        stamps.push((key, found));
    }
    Ok(Some(stamps))
}

fn matches_files(
    dir: &Path,
    owner: u32,
    files: &[FileData],
    seal: &Seal,
) -> io::Result<Option<Stamps>> {
    let mut buffer = vec![0; BLOCK];
    let mut stamps = Vec::with_capacity(files.len());
    for &(name, bytes, original) in files {
        let path = dir.join(name);
        let Some(stamp) = matches_file(
            &path,
            owner,
            original.map_or(Expected::Raw(bytes), Expected::Hash),
            name == "php",
            &mut buffer,
            seal.get(name).copied(),
        )?
        else {
            return Ok(None);
        };
        stamps.push((name.to_owned(), stamp));
    }
    Ok(Some(stamps))
}

#[derive(Clone, Copy)]
enum Expected {
    Raw(&'static [u8]),
    Hash(Fingerprint),
}

impl Expected {
    fn size(self) -> usize {
        match self {
            Expected::Raw(bytes) => bytes.len(),
            Expected::Hash((size, _)) => size,
        }
    }
}

// Check a cache file's type, owner, permissions and length without following
// a symlink.
fn file_metadata(
    path: &Path,
    owner: u32,
    expected: Expected,
    executable: bool,
) -> io::Result<Option<fs::Metadata>> {
    let file = fs::symlink_metadata(path)?;
    Ok((file.is_file()
        && file.uid() == owner
        && file.mode() & 0o022 == 0
        && file.len() == expected.size() as u64
        && (!executable || file.mode() & 0o100 != 0))
        .then_some(file))
}

// Return the file's stamp when its metadata and bytes are as expected. A
// file sealed with its current stamp was already read and checked in full.
fn matches_file(
    path: &Path,
    owner: u32,
    expected: Expected,
    executable: bool,
    buffer: &mut [u8],
    sealed: Option<Stamp>,
) -> io::Result<Option<Stamp>> {
    let Some(file) = file_metadata(path, owner, expected, executable)? else {
        return Ok(None);
    };
    let found = stamp(&file);
    if sealed == Some(found) {
        return Ok(Some(found));
    }
    // Stamp only the inode that was read, and only if it did not change
    // while it was read.
    let mut input = fs::File::open(path)?;
    if stamp(&input.metadata()?) != found {
        return Ok(None);
    }
    match expected {
        Expected::Raw(bytes) => {
            for chunk in bytes.chunks(buffer.len()) {
                input.read_exact(&mut buffer[..chunk.len()])?;
                if &buffer[..chunk.len()] != chunk {
                    return Ok(None);
                }
            }
        }
        Expected::Hash((size, digest)) => {
            if digest.len() != size.div_ceil(BLOCK) * 32 {
                return Ok(None);
            }
            for (index, hash) in digest.chunks_exact(32).enumerate() {
                let block = &mut buffer[..(size - index * BLOCK).min(BLOCK)];
                input.read_exact(block)?;
                if !verified_block(block, hash) {
                    return Ok(None);
                }
            }
        }
    }
    Ok((stamp(&input.metadata()?) == found).then_some(found))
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
    let index = APP.iter().find(|f| f.0 == "modules.idx").unwrap().1;
    let mut expected = BTreeMap::new();
    let mut hashes = MODULE_HASHES;
    for line in std::str::from_utf8(index).unwrap().lines() {
        let mut fields = line.split(' ').skip(2);
        let size: usize = fields.next().unwrap().parse().unwrap();
        let name = fields.next().unwrap();
        let (hash, rest) = hashes.split_at(size.div_ceil(BLOCK) * 32);
        hashes = rest;
        expected.insert(
            format!("{id}/__phpc__/{name}.bin"),
            Expected::Hash((size, hash)),
        );
    }
    assert!(hashes.is_empty());
    let seal = read_seal(&dir, owner);
    let stamps = match sealed_modules(&dir, owner, &expected, &seal) {
        Some(stamps) => stamps,
        None => walk_modules(&dir, owner, &expected, &seal, stamp(&meta))?.ok_or_else(invalid)?,
    };
    write_seal(&dir, &seal, &stamps);
    Ok((dir, lock))
}

// Every new entry changes its parent directory's change time. When the
// sealed root and every sealed directory are unchanged, the tree holds
// exactly the sealed entries, so only their stamps need checking.
fn sealed_modules(
    dir: &Path,
    owner: u32,
    expected: &BTreeMap<String, Expected>,
    seal: &Seal,
) -> Option<Stamps> {
    seal.get("/")?;
    let (directories, files): (Vec<_>, Vec<_>) =
        seal.iter().partition(|(key, _)| key.ends_with('/'));
    let size = directories.len().div_ceil(4).max(64);
    let checked = in_parallel(&directories, size, |batch| {
        let mut stamps = Vec::with_capacity(batch.len());
        for &(key, sealed) in batch {
            let root = key == "/";
            let meta = fs::symlink_metadata(dir.join(key.trim_end_matches('/')))?;
            let mask = if root { 0o077 } else { 0o022 };
            if !meta.is_dir()
                || meta.uid() != owner
                || meta.mode() & mask != 0
                || stamp(&meta) != *sealed
            {
                return Ok(None);
            }
            stamps.push((key.clone(), *sealed));
        }
        Ok(Some(stamps))
    });
    let mut stamps = checked.ok()??;
    let size = files.len().div_ceil(4).max(128);
    let checked = in_parallel(&files, size, |batch| {
        let mut stamps = Vec::with_capacity(batch.len());
        for &(name, sealed) in batch {
            let Some(&contents) = expected.get(name) else {
                return Ok(None);
            };
            match file_metadata(&dir.join(name), owner, contents, false)? {
                Some(meta) if stamp(&meta) == *sealed => {}
                _ => return Ok(None),
            }
            stamps.push((name.clone(), *sealed));
        }
        Ok(Some(stamps))
    });
    stamps.extend(checked.ok()??);
    Some(stamps)
}

fn walk_modules(
    dir: &Path,
    owner: u32,
    expected: &BTreeMap<String, Expected>,
    seal: &Seal,
    root: Stamp,
) -> io::Result<Option<Stamps>> {
    let mut stamps = vec![("/".to_owned(), root)];
    let mut dirs = vec![dir.to_owned()];
    let mut buffer = vec![0; BLOCK];
    while let Some(subdir) = dirs.pop() {
        for entry in fs::read_dir(subdir)? {
            let path = entry?.path();
            let Some(relative) = path.strip_prefix(dir).unwrap().to_str() else {
                return Ok(None);
            };
            if let Some(&contents) = expected.get(relative) {
                let sealed = seal.get(relative).copied();
                let Some(found) = matches_file(&path, owner, contents, false, &mut buffer, sealed)?
                else {
                    return Ok(None);
                };
                stamps.push((relative.to_owned(), found));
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
                    return Ok(None);
                }
                stamps.push((prefix, stamp(&meta)));
                dirs.push(path);
            }
        }
    }
    Ok(Some(stamps))
}

// Creating a sibling directory elects one publisher for a missing tree.
// The marker never authorizes reuse. All readers still verify the payload.
// Only its creator removes it, and only while empty.
struct Publishing(PathBuf);

impl Drop for Publishing {
    fn drop(&mut self) {
        let _ = fs::remove_dir(&self.0);
    }
}

fn coordinate(cache: &Path, owner: u32) -> Option<Publishing> {
    use std::time::{Duration, Instant};
    let marker = cache.with_extension("installing");
    let deadline = Instant::now() + Duration::from_secs(3);
    loop {
        if !matches!(fs::symlink_metadata(cache), Err(e) if e.kind() == io::ErrorKind::NotFound) {
            return None;
        }
        match fs::DirBuilder::new().mode(0o700).create(&marker) {
            Ok(()) => return Some(Publishing(marker)),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
            Err(_) => return None,
        }
        // Never follow a foreign marker or wait indefinitely for a failed
        // publisher. A stale marker can delay only a missing cache.
        if Instant::now() >= deadline {
            return None;
        }
        match fs::symlink_metadata(&marker) {
            Ok(m) if m.is_dir() && m.uid() == owner && m.mode() & 0o077 == 0 => {}
            Err(e) if e.kind() == io::ErrorKind::NotFound => continue,
            _ => return None,
        }
        std::thread::sleep(Duration::from_millis(5));
    }
}

fn cached(parent: &Path, work: &Path, key: &str, files: &[FileData]) -> io::Result<PathBuf> {
    let cache = parent.join(key);
    let owner = fs::metadata(work)?.uid();
    let _publisher = coordinate(&cache, owner);
    let trace = |action: &str| {
        if env::var_os("PHPC_CACHE_TRACE").is_some() {
            eprintln!("phpc_cache {} {action}", key.rsplit_once('-').unwrap().0);
        }
    };
    // Also check after winning the marker. Another launcher may have
    // finished and removed its marker between our lookup and mkdir.
    if matches_cache(&cache, owner, files).unwrap_or(false) {
        trace("verified");
        return Ok(cache);
    }
    let fresh = work.join(key);
    fs::DirBuilder::new().mode(0o700).create(&fresh)?;
    if key == RUNTIME_CACHE {
        unpack_runtime(&fresh)?;
    } else {
        unpack(&fresh, files)?;
    }
    // A timeout or unusable marker keeps the original uncoordinated path.
    // Leave even an empty damaged directory untouched.
    if matches!(fs::symlink_metadata(&cache), Err(e) if e.kind() == io::ErrorKind::NotFound)
        && fs::rename(&fresh, &cache).is_ok()
    {
        trace("published");
        Ok(cache)
    } else {
        trace("private");
        Ok(fresh)
    }
}

fn run() -> io::Result<ExitCode> {
    let started = std::time::Instant::now();
    let parent = env::temp_dir().canonicalize()?;
    let work = scratch(&parent)?;
    let owner = fs::metadata(&work.0)?.uid();
    // Independent trees. Finish all validation before spawning PHP. When
    // workers are unavailable the same checks run on the calling thread.
    let (dir, native, runtime_ready, project, modules) =
        std::thread::scope(|scope| -> io::Result<_> {
            let check_modules = || module_cache(&parent, owner, ID.unwrap()).ok();
            let check_runtime = || -> io::Result<_> {
                let dir = cached(&parent, &work.0, RUNTIME_CACHE, RUNTIME)?;
                let native = cached(&parent, &work.0, NATIVE_CACHE, NATIVE)?;
                Ok((dir, native, started.elapsed()))
            };
            let runtime_task = std::thread::Builder::new().spawn_scoped(scope, check_runtime);
            let vm_task = if PROJECT_VM {
                std::thread::Builder::new()
                    .spawn_scoped(scope, check_modules)
                    .ok()
            } else {
                None
            };
            let project = if PROJECT_VM || ID.is_none() {
                Some(cached(&parent, &work.0, PROJECT_CACHE, APP)?)
            } else {
                None
            };
            let modules = if PROJECT_VM {
                vm_task.map_or_else(check_modules, |task| task.join().unwrap())
            } else {
                None
            };
            let (dir, native, runtime_ready) = match runtime_task {
                Ok(task) => task.join().unwrap()?,
                Err(_) => check_runtime()?,
            };
            Ok((dir, native, runtime_ready, project, modules))
        })?;
    let mut php = if let Some(id) = ID {
        let mut cmd = launch::loader(
            &dir.join("php"),
            &dir.join("opcache.so"),
            modules.as_ref().map_or(&work.0, |(path, _lock)| path),
            &native.join("native.so"),
            &dir,
            SHARED,
        );
        cmd.arg("-d")
            .arg(format!("extension_dir={}", dir.display()));
        if PROJECT_VM {
            let project = project.unwrap();
            cmd.arg("-d")
                .arg(format!("phpc.project={}", project.display()));
            if APP.iter().any(|f| f.0 == "paths.idx") {
                launch::application(
                    cmd,
                    &work.0,
                    id,
                    &format!("/__phpc__/{ENTRY}"),
                    Some(&project.join("paths.idx")),
                )?
            } else {
                cmd.arg("-d")
                    .arg(format!("phpc.system_id={id}"))
                    .arg("-f")
                    .arg(project.join("app").join(ENTRY))
                    .arg("--");
                cmd
            }
        } else {
            unpack(&work.0, APP)?;
            let prefix = format!("{id}/__phpc__/");
            let names = APP.iter().map(|f| {
                f.0.strip_prefix(&prefix)
                    .unwrap()
                    .strip_suffix(".bin")
                    .unwrap()
            });
            let paths = launch::paths(&work.0, names)?;
            launch::application(
                cmd,
                &work.0,
                id,
                &format!("/__phpc__/{ENTRY}"),
                Some(&paths),
            )?
        }
    } else {
        // Composer and framework code use real stat, glob and file reads.
        let project = project.unwrap();
        let mut cmd = std::process::Command::new(dir.join("php"));
        cmd.arg("-n");
        launch::extensions(&mut cmd, &dir, SHARED);
        cmd.arg("-d")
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

mod assets;
pub(super) mod laravel;
use crate::Result;
pub(super) use assets::Assets;
use sha2::{Digest, Sha256};
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

// Recomputed by phpc_verify_images before readiness. Hash the stored form so
// verification doesn't require inflating every module or starting a request.
pub(super) struct Integrity(Sha256);

impl Integrity {
    pub fn new(entry: &str) -> Self {
        Self(Sha256::new().chain_update(entry).chain_update([0]))
    }

    pub fn record(&mut self, name: &str, asset: bool, length: usize, stored: &[u8]) {
        self.0.update(name);
        self.0.update([0, u8::from(asset)]);
        self.0.update(length.to_ne_bytes());
        self.0.update(stored.len().to_ne_bytes());
        self.0.update(stored);
    }

    pub(super) fn update(&mut self, data: &[u8]) {
        self.0.update(data);
    }

    pub fn finish(self, root: &Path, size: usize, public_size: usize) -> Result<()> {
        let bytes = self.0.finalize();
        fs::write(
            root.join("integrity.h"),
            format!(
                "#define IMAGE_SIZE {size}\n#define PUBLIC_SIZE {public_size}\nstatic const unsigned char expected[] = {{ {} }};\n",
                bytes
                    .iter()
                    .map(u8::to_string)
                    .collect::<Vec<_>>()
                    .join(",")
            ),
        )?;
        Ok(())
    }
}

pub(super) enum Host {
    Site,
    #[cfg(test)]
    Harness(PathBuf),
}

pub(super) fn inputs(
    args: &[OsString],
    composer: bool,
) -> Result<(&Path, &Path, &[OsString], bool)> {
    let usage = "expected phpc build --web [--composer] [entry.php [module.php ...]] -o FILE";
    let [files @ .., flag, output] = args else {
        return Err(usage.into());
    };
    if flag != "-o"
        || output.is_empty()
        || output.as_encoded_bytes().starts_with(b"-")
        || files
            .iter()
            .any(|arg| arg.as_encoded_bytes().starts_with(b"-"))
    {
        return Err(usage.into());
    }
    let output = Path::new(output);
    if let Some((entry, modules)) = files.split_first() {
        if composer && !modules.is_empty() {
            return Err("Composer builds discover modules automatically".into());
        }
        return Ok((Path::new(entry), output, modules, composer));
    }
    let entry = ["public/index.php", "index.php"]
        .into_iter()
        .map(Path::new)
        .find(|path| path.is_file())
        .ok_or("no public/index.php or index.php found, specify an entry before -o")?;
    Ok((
        entry,
        output,
        &[],
        composer || Path::new("composer.json").is_file(),
    ))
}

pub(super) fn document_root(project: &Path, dir: &Path) -> Result<String> {
    let path = dir
        .canonicalize()
        .map_err(|_| "missing --public-root directory")?;
    let name = path
        .strip_prefix(project)
        .ok()
        .and_then(Path::to_str)
        .ok_or("--public-root must be inside the Composer project")?;
    if std::env::current_dir()?.join(dir) != path
        || dir.is_symlink()
        || !path.is_dir()
        || name.is_empty()
        || !name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_./".contains(&b))
    {
        return Err(
            "choose a dedicated, unlinked --public-root directory with a simple name".into(),
        );
    }
    Ok(name.to_owned())
}

pub(super) fn library(runtime: &Path) -> Result<PathBuf> {
    let path = std::env::var_os("PHPC_SERVER_LIB")
        .map(PathBuf::from)
        .unwrap_or_else(|| runtime.join("libphpc_server_v1.a"));
    if !path.is_file() {
        return Err(format!("missing Rust server library {}: build server/Cargo.toml and set PHPC_SERVER_LIB to libphpc_server_v1.a", path.display()).into());
    }
    Ok(path.canonicalize()?)
}

pub(super) fn link(cc: &mut Command, root: &Path, host: Host) -> Result<()> {
    fs::write(root.join("web.h"), include_str!("web/web.h"))?;
    fs::write(root.join("web.c"), include_str!("web/web.c"))?;
    fs::write(root.join("worker.h"), include_str!("web/worker.h"))?;
    // web.h includes libc headers before php.h can enable GNU prototypes.
    #[cfg(target_os = "linux")]
    cc.arg("-D_GNU_SOURCE");
    cc.args(["-DPHPC_WEB=1", "-I.", "web.c"]);
    match host {
        Host::Site => {
            fs::write(root.join("site.c"), include_str!("web/site.c"))?;
            cc.arg("site.c");
        }
        #[cfg(test)]
        Host::Harness(path) => {
            cc.arg(path.canonicalize()?);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests;

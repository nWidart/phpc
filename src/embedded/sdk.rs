// Downloaded SDKs are a matched set. The archive digest must be checked
// separately, before invoking even the compiler from the distribution.
use crate::{Result, digest};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

const SERVER: &str = "libphpc_server_v1.a";
const OPCACHE: &str = "lib/php/extensions/no-debug-non-zts-20240924/opcache.so";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    format: u32,
    platform: String,
    arch: String,
    phpc: String,
    php_abi: String,
    web_library: String,
    web_library_version: String,
    site_entry: String,
    extensions: Vec<String>,
    sha256: BTreeMap<String, String>,
}

fn verify(dir: &Path, system: &str, web: bool) -> Result<()> {
    let manifest: Manifest = serde_json::from_slice(&fs::read(dir.join("sdk.json"))?)?;
    let arch = env::consts::ARCH;
    if manifest.format != 3 || manifest.platform != system || manifest.arch != arch {
        return Err(format!("expected phpc SDK v3 for {system}-{arch}").into());
    }
    if manifest.php_abi != "8.4.29-20240924-nts-no-debug" {
        return Err("expected PHP 8.4.29 NTS, non-debug module API 20240924".into());
    }
    if manifest.phpc != env!("CARGO_PKG_VERSION")
        || manifest.web_library != SERVER
        || manifest.web_library_version != "0.1.0"
        || !manifest.site_entry.starts_with("phpc_site_")
        || !include_str!("web/site.c").contains(&format!("{}(", manifest.site_entry))
    {
        return Err(format!(
            "compiler and Rust web library versions do not match (SDK phpc {}, server {} with {})",
            manifest.phpc, manifest.web_library_version, manifest.site_entry
        )
        .into());
    }
    if web && env::var_os("PHPC_SERVER_LIB").is_some() {
        return Err("unset PHPC_SERVER_LIB to use the bundled Rust web library".into());
    }
    for required in [
        "bin/phpc",
        "bin/php",
        "bin/php-config",
        "producer.o",
        "libphpc.a",
        "modules.tsv",
        "include/php/main/php.h",
        OPCACHE,
        SERVER,
        "embedded.version",
    ] {
        if !manifest.sha256.contains_key(required) {
            return Err(format!("missing checksum for {required}").into());
        }
    }
    if digest(&fs::read(env::current_exe()?)?) != manifest.sha256["bin/phpc"] {
        return Err("use bin/phpc from this SDK".into());
    }
    for (name, expected) in &manifest.sha256 {
        if !Path::new(name)
            .components()
            .all(|c| matches!(c, std::path::Component::Normal(_)))
        {
            return Err("invalid phpc SDK file name".into());
        }
        let bytes = fs::read(dir.join(name)).map_err(|e| format!("{name}: {e}"))?;
        if digest(&bytes) != *expected {
            return Err(format!("checksum mismatch for {name}").into());
        }
    }
    let table = fs::read_to_string(dir.join("modules.tsv"))?;
    let names: Vec<_> = table
        .lines()
        .filter_map(|s| s.split_once('\t').map(|r| r.0))
        .collect();
    if names != manifest.extensions {
        return Err("extension registry differs from modules.tsv".into());
    }
    // Zend reorders modules as it starts their dependencies.
    let mut loaded = super::extensions::loaded(&dir.join("bin/php"))?;
    loaded.retain(|name| name != "core");
    let mut expected = manifest.extensions;
    loaded.sort_unstable();
    expected.sort_unstable();
    if loaded != expected {
        return Err("PHP extensions differ from the SDK registry".into());
    }
    Ok(())
}

pub(super) fn opcache(dir: &Path, web: bool) -> Result<PathBuf> {
    let system = if cfg!(target_os = "macos") {
        "darwin"
    } else {
        "linux"
    };
    let expected = format!("phpc-8.4.29-{system}-{}", env::consts::ARCH);
    let version = fs::read_to_string(dir.join("embedded.version"))
        .map_err(|e| format!("check PHPC_EMBED_RUNTIME, missing embedded.version: {e}"))?;
    let version = version.trim();
    if version == format!("{expected}-v3") {
        if dir.to_string_lossy().contains(char::is_whitespace) {
            return Err("extract the phpc SDK to a path without whitespace".into());
        }
        verify(dir, system, web).map_err(|e| {
            format!("invalid phpc SDK: {e}. Reinstall the matching {expected}-v3 SDK")
        })?;
        return Ok(dir.join(OPCACHE));
    }
    // Private v1/v2 installs have a fixed extension_dir and no manifest.
    let legacy = cfg!(all(target_os = "macos", target_arch = "aarch64"))
        && version == "phpc-8.4.29-arm64-v1";
    if (!legacy && version != format!("{expected}-v2"))
        || dir.join("sdk.json").try_exists()?
        || !["bin/php", "bin/php-config", "libphpc.a"]
            .iter()
            .all(|p| dir.join(p).is_file())
    {
        return Err(format!("unsupported embedded PHP toolchain {version}, expected {expected}-v2 or matching phpc SDK v3").into());
    }
    Ok("opcache".into())
}

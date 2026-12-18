// A file-backed bundle carries only explicitly requested files. Its compiled
// paths initially point inside the output directory. Moving the bundle changes
// OPcache's absolute keys, so rebuild those keys in the private launch cache.
use super::{Manifest, Result, digest, module_name, module_root};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Files {
    hashes: BTreeMap<String, String>,
    rewritten: String,
}

fn relative(name: &str) -> Result<&str> {
    if name.split('/').any(|p| matches!(p, "" | "." | ".."))
        || !name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"/_-. ".contains(&b))
    {
        return Err(format!("invalid bundle file: {name}").into());
    }
    Ok(name)
}

fn checked_path(base: &Path, name: &str) -> Result<PathBuf> {
    let path = base.join(relative(name)?);
    if path.canonicalize()? != path || !path.is_file() {
        return Err(format!("expected a regular file without symlinks: {name}").into());
    }
    Ok(path)
}

fn text(path: &Path) -> Result<&str> {
    module_root(Some(path.to_str().ok_or("invalid bundle path")?))
}

pub(crate) fn pack(
    entry: &Path,
    out: &Path,
    args: &[OsString],
    selection: &crate::extensions::Selection,
) -> Result<()> {
    let base = entry
        .parent()
        .ok_or("missing entry directory")?
        .join(".")
        .canonicalize()?;
    let name = module_name(
        entry
            .file_name()
            .and_then(|n| n.to_str())
            .ok_or("invalid entry")?,
        false,
    )?;
    let parent = out
        .parent()
        .ok_or("missing output directory")?
        .join(".")
        .canonicalize()?;
    let target = parent.join(out.file_name().ok_or("missing bundle name")?);
    let prefix = target.join("files");
    let prefix = text(&prefix)?;
    if out.try_exists()? {
        return Err("bundle output already exists".into());
    }
    let tmp = tempfile::tempdir()?;
    let root = tmp.path().canonicalize()?;
    let tree = root.join("files");
    let mut hashes = BTreeMap::new();
    let mut modules = Vec::new();
    let mut snapshot = |file: &str| -> Result<()> {
        let bytes = fs::read(checked_path(&base, file)?)?;
        let path = tree.join(file);
        fs::create_dir_all(path.parent().unwrap())?;
        // create_new also catches collisions on case-insensitive hosts.
        fs::File::create_new(path)?.write_all(&bytes)?;
        hashes.insert(file.to_owned(), digest(&bytes));
        Ok(())
    };
    snapshot(name)?;
    let mut args = args.iter();
    while let Some(arg) = args.next() {
        let path = if arg == "--asset" {
            args.next().ok_or("expected a file after --asset")?
        } else {
            module_name(arg.to_str().ok_or("invalid module")?, true)?;
            modules.push(arg.clone());
            arg
        };
        snapshot(path.to_str().ok_or("invalid file name")?)?;
    }
    let extensions = selection.package(&root)?;
    let app = super::compile(
        &tree.join(name),
        &modules,
        &root,
        Some(prefix),
        Some(&base),
        || super::host_loader(&root, extensions.as_ref()),
    )?;
    let files = Files {
        hashes,
        rewritten: digest(&fs::read(root.join("main.php"))?),
    };
    super::write_bundle(
        out,
        &root,
        app,
        Some(prefix.to_owned()),
        Some(files),
        extensions,
    )
}

impl Files {
    pub(super) fn write(&self, root: &Path, out: &Path) -> Result<()> {
        for name in self.hashes.keys() {
            let path = out.join("files").join(name);
            fs::create_dir_all(path.parent().unwrap())?;
            fs::copy(root.join("files").join(name), path)?;
        }
        fs::copy(root.join("main.php"), out.join("entry.vm.php"))?;
        Ok(())
    }

    pub(super) fn verify(&self, bundle: &Path, manifest: &Manifest, root: &Path) -> Result<String> {
        let base = bundle.canonicalize()?;
        let tree = base.join("files");
        let prefix = text(&tree)?;
        if !manifest
            .modules
            .keys()
            .all(|name| self.hashes.contains_key(name))
        {
            return Err("missing file for compiled module".into());
        }
        for (name, hash) in &self.hashes {
            let path = checked_path(&tree, name)?;
            if manifest.local_root.as_deref() != Some(prefix)
                && name != &manifest.entry
                && manifest.modules.contains_key(name)
            {
                // Relocate from exactly the bytes verified here.
                super::stage(&path, &root.join("inputs").join(name), hash)?;
            } else {
                super::verified(&path, hash)?;
            }
        }
        super::stage(
            &checked_path(&base, "entry.vm.php")?,
            &root.join("main.php"),
            &self.rewritten,
        )?;
        Ok(prefix.to_owned())
    }

    pub(super) fn relocate(&self, root: &Path, prefix: &str, manifest: &Manifest) -> Result<()> {
        let entry = &manifest.entry;
        let namespace = format!("Phpc_{}", self.hashes[entry]);
        for module in manifest.modules.keys() {
            let path = format!("{prefix}/{module}");
            let source = if module == entry {
                root.join("main.php")
            } else {
                root.join("inputs").join(module)
            };
            super::cache_module(
                super::host_loader(root, manifest.extensions.as_ref()),
                &namespace,
                &source,
                &path,
                true,
            )?;
            let artifact = root
                .join(&manifest.system_id)
                .join(&prefix[1..])
                .join(format!("{module}.bin"));
            if !artifact.is_file() {
                return Err(format!("missing relocated module {module}").into());
            }
        }
        Ok(())
    }
}

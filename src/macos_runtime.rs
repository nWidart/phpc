//! Package the Mach-O dependencies of a trusted, single-architecture PHP installation.
use crate::Result;
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io;
use std::os::unix::fs::PermissionsExt;
use std::path::{Component, Path, PathBuf};
use std::process::Command;

fn run(cmd: &mut Command) -> Result<String> {
    let output = cmd.output().map_err(|e| format!("{cmd:?}: {e}"))?;
    if !output.status.success() {
        return Err(format!(
            "{cmd:?} failed ({}): {}",
            output.status,
            String::from_utf8_lossy(&output.stderr)
        )
        .into());
    }
    Ok(String::from_utf8(output.stdout)?)
}

#[derive(Default, PartialEq)]
struct Image {
    id: Option<String>,
    libraries: Vec<String>,
    rpaths: Vec<String>,
}

// Unlike otool -L, -l distinguishes an install ID from a dependency and shows
// the run paths we must remove, even when no dependency uses them.
fn inspect(file: &Path) -> Result<Image> {
    let listing = run(Command::new("/usr/bin/otool")
        .args(["-arch", "all", "-l"])
        .arg(file))?;
    if listing.lines().filter(|s| *s == "Load command 0").count() != 1 {
        return Err(format!(
            "expected a single-architecture Mach-O file: {}",
            file.display()
        )
        .into());
    }

    let mut image = Image::default();
    for block in listing.split("\nLoad command ").skip(1) {
        let cmd = block
            .lines()
            .nth(1)
            .and_then(|s| s.trim().strip_prefix("cmd "))
            .ok_or("unexpected otool load command")?;
        let value = |key: &str| -> Result<String> {
            let path = block
                .lines()
                .find_map(|s| s.trim_start().strip_prefix(key))
                .and_then(|s| s.rsplit_once(" (offset "))
                .ok_or_else(|| format!("unrecognized {cmd} in {}", file.display()))?;
            Ok(path.0.to_owned())
        };
        match cmd {
            "LC_ID_DYLIB" => image.id = Some(value("name ")?),
            "LC_RPATH" => image.rpaths.push(value("path ")?),
            "LC_LOAD_DYLIB"
            | "LC_LOAD_WEAK_DYLIB"
            | "LC_REEXPORT_DYLIB"
            | "LC_LOAD_UPWARD_DYLIB"
            | "LC_LAZY_LOAD_DYLIB" => image.libraries.push(value("name ")?),
            "LC_LOAD_DYLINKER" if value("name ")? == "/usr/lib/dyld" => (),
            "LC_LOAD_DYLINKER" | "LC_DYLD_ENVIRONMENT" | "LC_LOADFVMLIB" => {
                return Err(format!("unsupported {cmd} in {}", file.display()).into());
            }
            _ => (),
        }
    }
    Ok(image)
}

fn system(path: &Path) -> bool {
    // These may only exist in the shared cache, so don't canonicalize them.
    (path.starts_with("/usr/lib") || path.starts_with("/System/Library"))
        && !path.components().any(|c| c == Component::ParentDir)
}

fn expand(path: &str, loader: &Path, executable: &Path) -> Result<PathBuf> {
    let path = Path::new(path);
    if path.is_absolute() {
        Ok(path.to_owned())
    } else if let Ok(rest) = path.strip_prefix("@loader_path") {
        Ok(loader.join(rest))
    } else if let Ok(rest) = path.strip_prefix("@executable_path") {
        Ok(executable.join(rest))
    } else {
        Err(format!("unsupported Mach-O path {path:?} in {}", loader.display()).into())
    }
}

struct Runtime<'a> {
    executable: &'a Path,
    out: &'a Path,
    names: BTreeMap<PathBuf, String>,
}

impl Runtime<'_> {
    fn copy_image(
        &mut self,
        src: &Path,
        name: &str,
        inherited: &[PathBuf],
    ) -> Result<Vec<PathBuf>> {
        if !src.is_file() {
            return Err(format!("expected a regular file: {}", src.display()).into());
        }
        let dst = self.out.join(name);
        // Never follow an existing destination or inherit a read-only install mode.
        let mut copy = File::create_new(&dst)?;
        io::copy(&mut File::open(src)?, &mut copy)?;
        copy.set_permissions(fs::Permissions::from_mode(0o755))?;
        drop(copy);

        let mut image = inspect(&dst)?;
        let loader = src.parent().ok_or("missing loader directory")?;
        let mut edit = Command::new("/usr/bin/install_name_tool");
        if let Some(id) = &mut image.id {
            *id = format!("@loader_path/{name}");
            edit.arg("-id").arg(id);
        } else if name.ends_with(".dylib") {
            return Err(format!("missing dylib install ID in {}", src.display()).into());
        }

        // dyld searches the loading image's paths before its ancestors'.
        let mut paths = Vec::new();
        for path in image.rpaths.drain(..) {
            paths.push(expand(&path, loader, self.executable)?);
            edit.arg("-delete_rpath").arg(path);
        }
        paths.extend_from_slice(inherited);

        for link in &mut image.libraries {
            let new = self.relocate(src, link, &paths)?;
            if *link != new {
                edit.arg("-change").arg(&link).arg(&new);
                *link = new;
            }
        }

        if edit.get_args().len() > 0 {
            run(edit.arg(&dst))?;
            // install_name_tool silently ignores unmatched -change arguments.
            if inspect(&dst)? != image {
                return Err(format!("incomplete relocation of {}", src.display()).into());
            }
        }
        run(Command::new("/usr/bin/codesign")
            .args(["--force", "--sign", "-", "--timestamp=none"])
            .arg(&dst))?;
        Ok(paths)
    }

    fn relocate(&mut self, src: &Path, link: &str, paths: &[PathBuf]) -> Result<String> {
        let path = if let Ok(rest) = Path::new(link).strip_prefix("@rpath") {
            paths
                .iter()
                .map(|dir| dir.join(rest))
                .find(|p| p.is_file())
                .ok_or_else(|| format!("unresolved {link} in {}", src.display()))?
        } else {
            expand(
                link,
                src.parent().ok_or("missing loader directory")?,
                self.executable,
            )?
        };
        if system(&path) {
            return Ok(path.to_str().ok_or("non-UTF-8 system path")?.to_owned());
        }

        let source = path
            .canonicalize()
            .map_err(|e| format!("cannot resolve {link} in {}: {e}", src.display()))?;
        // Register before descending so aliases, cycles and equal basenames
        // all get one short, unambiguous name per canonical file.
        if !self.names.contains_key(&source) {
            let name = format!("lib{}.dylib", self.names.len());
            self.names.insert(source.clone(), name.clone());
            self.copy_image(&source, &name, paths)?;
        }
        Ok(format!("@loader_path/{}", self.names[&source]))
    }
}

pub fn stage(
    php: &Path,
    opcache: Option<&Path>,
    out: &Path,
    extensions: &crate::extensions::Selection,
) -> Result<()> {
    if fs::read_dir(out)?.next().is_some() {
        return Err("runtime staging directory must be empty".into());
    }
    let php = php.canonicalize()?;
    let out = out.canonicalize()?;
    let mut runtime = Runtime {
        executable: php.parent().ok_or("missing PHP directory")?,
        out: &out,
        names: BTreeMap::new(),
    };
    // Directory bundles retain the original host PHP and OPcache. Copy only
    // the selected modules and their own library dependency graph there.
    let paths = if let Some(opcache) = opcache {
        let paths = runtime.copy_image(&php, "php", &[])?;
        runtime.copy_image(&opcache.canonicalize()?, "opcache.so", &paths)?;
        paths
    } else {
        Vec::new()
    };
    for module in &extensions.shared {
        let name = format!("{module}.so");
        runtime.copy_image(
            &extensions.directory.join(&name).canonicalize()?,
            &name,
            &paths,
        )?;
    }
    Ok(())
}

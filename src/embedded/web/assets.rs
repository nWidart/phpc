// Only web builds walk the document root. This inventory never becomes
// part of the virtual PHP filesystem or the compiler's input module list.
use super::Integrity;
use crate::{Result, vm};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::{Read, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};

#[derive(Default)]
pub(crate) struct Assets {
    root: PathBuf,
    files: BTreeMap<String, &'static str>,
}

fn media_type(name: &str) -> Option<&'static str> {
    let ext = name.rsplit_once('.')?.1.to_ascii_lowercase();
    Some(match ext.as_str() {
        "css" => "text/css",
        "js" | "mjs" => "text/javascript",
        "gif" => "image/gif",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "svg" => "image/svg+xml",
        "webp" => "image/webp",
        "avif" => "image/avif",
        "ico" => "image/x-icon",
        "woff" => "font/woff",
        "woff2" => "font/woff2",
        "ttf" => "font/ttf",
        "otf" => "font/otf",
        _ => return None,
    })
}

// A plain index.php can live at the project root. Never descend into
// application code, dependencies, configuration or mutable state.
fn private(name: &str) -> bool {
    if name.starts_with('.')
        || name.contains(['\\', '%', '?', '#', ':'])
        || name.chars().any(char::is_control)
    {
        return true;
    }
    let lower = name.to_ascii_lowercase();
    const RESERVED: &[&str] = &[
        "__phpc__",
        "vendor",
        "node_modules",
        "app",
        "bootstrap",
        "config",
        "database",
        "resources",
        "routes",
        "src",
        "tests",
        "templates",
        "storage",
        "uploads",
        "cache",
        "logs",
        "sessions",
        "tmp",
        "var",
        "runtime",
        "state",
        "writable",
    ];
    const SENSITIVE: &[&str] = &[
        "private",
        "secret",
        "secrets",
        "credentials",
        "auth",
        "env",
        "key",
        "pem",
        "p12",
        "pfx",
        "sqlite",
        "log",
        "phar",
        "phps",
        "phtml",
        "inc",
        "blade",
        "twig",
        "tpl",
    ];
    RESERVED.contains(&lower.as_str())
        || lower.split('.').any(|part| {
            SENSITIVE.contains(&part)
                || part
                    .strip_prefix("php")
                    .is_some_and(|s| s.bytes().all(|b| b.is_ascii_digit()))
        })
}

fn read(path: &Path) -> Result<Vec<u8>> {
    // Discovery and packing happen separately. Reject a directory replaced
    // with an escaping link between the two, and never open a final symlink.
    if path.canonicalize()? != path {
        return Err(format!("web asset path changed: {}", path.display()).into());
    }
    let mut file = fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW)
        .open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file() || meta.nlink() != 1 {
        return Err(format!(
            "expected a regular web asset without hard links: {}",
            path.display()
        )
        .into());
    }
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes)?;
    // Match source.php regardless of the builder's short_open_tag setting.
    if bytes.windows(2).any(|s| s == b"<?") {
        return Err(format!("PHP tag in web asset: {}", path.display()).into());
    }
    Ok(bytes)
}

impl Assets {
    pub(crate) fn discover(
        entry: &Path,
        staging: &Path,
        app: &vm::Compiled,
        resources: &mut Vec<String>,
    ) -> Result<Self> {
        let prefix = app.entry.rfind('/').map_or("", |i| &app.entry[..=i]);
        let dir = entry.parent().ok_or("missing document root")?.join(".");
        Self::collect(&dir, staging, prefix, app.modules.keys(), resources)
    }

    pub(in crate::embedded) fn collect<'a>(
        dir: &Path,
        staging: &Path,
        prefix: &str,
        private: impl Iterator<Item = &'a String>,
        resources: &mut Vec<String>,
    ) -> Result<Self> {
        let mut assets = Self {
            root: dir.canonicalize()?,
            ..Self::default()
        };
        let relative = |s: &String| s.strip_prefix(prefix).map(str::to_ascii_lowercase);
        let mut taken: BTreeSet<_> = private
            .filter_map(relative)
            .chain(resources.iter().filter_map(relative))
            .collect();
        assets.walk("", &mut taken)?;

        // These files are inputs to PHP's Vite helpers, never public URLs.
        for name in [
            "build/manifest.json",
            "build/.vite/manifest.json",
            ".vite/manifest.json",
            "dist/.vite/manifest.json",
        ] {
            let from = assets.root.join(name);
            if !from.is_file() || from.canonicalize()? != from {
                continue;
            }
            if !taken.insert(name.into()) {
                return Err(format!("web resource collision: {name}").into());
            }
            assets.copy_private(name, prefix, staging, resources)?;
        }
        Ok(assets)
    }

    pub(in crate::embedded) fn inputs(&self) -> impl Iterator<Item = PathBuf> + '_ {
        self.files.keys().map(|name| self.root.join(name))
    }

    pub(super) fn contains(&self, name: &str) -> bool {
        self.files.contains_key(name)
    }

    pub(super) fn copy_private(
        &self,
        name: &str,
        prefix: &str,
        staging: &Path,
        resources: &mut Vec<String>,
    ) -> Result<()> {
        let virtual_name = format!("{prefix}{name}");
        let dest = staging.join("app").join(&virtual_name);
        fs::create_dir_all(dest.parent().unwrap())?;
        fs::File::create_new(dest)?.write_all(&read(&self.root.join(name))?)?;
        resources.push(virtual_name);
        Ok(())
    }

    fn walk(&mut self, prefix: &str, taken: &mut BTreeSet<String>) -> Result<()> {
        for entry in fs::read_dir(self.root.join(prefix))? {
            let entry = entry?;
            let Ok(name) = entry.file_name().into_string() else {
                continue;
            };
            if private(&name) {
                continue;
            }
            let relative = format!("{prefix}{name}");
            let kind = entry.file_type()?;
            if kind.is_dir() {
                self.walk(&format!("{relative}/"), taken)?;
            } else if kind.is_file()
                && let Some(mime) = media_type(&name)
            {
                if !taken.insert(relative.to_ascii_lowercase()) {
                    return Err(format!("web asset collision: {relative}").into());
                }
                self.files.insert(relative, mime);
            }
        }
        Ok(())
    }

    // Public records follow the private image range. Only this suffix is
    // passed to Rust. The worker verifies both ranges before readiness.
    pub(crate) fn append(&self, out: &mut fs::File, integrity: &mut Integrity) -> Result<usize> {
        let mut size = 0;
        for (name, mime) in &self.files {
            let bytes = read(&self.root.join(name))?;
            let head = format!("/{name}\0{mime}\0");
            for part in [head.as_bytes(), &(bytes.len() as u64).to_be_bytes(), &bytes] {
                out.write_all(part)?;
                integrity.update(part);
                size += part.len();
            }
        }
        println!("{} public assets ({size} bytes stored)", self.files.len());
        Ok(size)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    fn app() -> vm::Compiled {
        vm::Compiled {
            system_id: String::new(),
            entry: "public/index.php".into(),
            modules: [("public/index.php".into(), String::new())].into(),
        }
    }

    #[test]
    fn rejects_collisions_with_private_resources_or_code_even_across_case() {
        let dir = tempfile::tempdir().unwrap();
        let entry = dir.path().join("index.php");
        fs::write(dir.path().join("App.js"), "public").unwrap();
        let mut application = app();
        let name = "public/app.js".to_string();
        let mut resources = vec![name.clone()];
        assert!(Assets::discover(&entry, dir.path(), &application, &mut resources).is_err());
        application.modules.insert(name, String::new());
        assert!(Assets::discover(&entry, dir.path(), &application, &mut Vec::new()).is_err());
    }

    #[test]
    fn only_manifest_is_staged_for_php_and_linked_directories_are_skipped() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("public");
        fs::create_dir_all(root.join("build")).unwrap();
        fs::write(root.join("build/manifest.json"), b"{}").unwrap();
        fs::write(root.join("build/app.d13.css"), b"body{}").unwrap();
        fs::write(root.join("build/app.d13.js"), b"ok").unwrap();
        fs::write(root.join("build/app.d13.js.map"), b"source").unwrap();
        fs::write(dir.path().join("outside.js"), b"no").unwrap();
        fs::write(dir.path().join("manifest.json"), b"no").unwrap();
        symlink("..", root.join(".vite")).unwrap();
        symlink("..", root.join("escape")).unwrap();
        symlink("../outside.js", root.join("alias.js")).unwrap();
        let mut resources = Vec::new();
        let assets =
            Assets::discover(&root.join("index.php"), dir.path(), &app(), &mut resources).unwrap();
        assert_eq!(resources, ["public/build/manifest.json"]);
        assert_eq!(
            fs::read(dir.path().join("app/public/build/manifest.json")).unwrap(),
            b"{}"
        );
        assert_eq!(
            assets.files.keys().collect::<Vec<_>>(),
            ["build/app.d13.css", "build/app.d13.js"]
        );
    }

    #[test]
    fn renamed_php_and_hard_links_are_not_packaged() {
        let dir = tempfile::tempdir().unwrap();
        let asset = dir.path().canonicalize().unwrap().join("photo.jpg");
        for bytes in [
            "prefix <?PhP echo 1;",
            "<?= 1 ?>",
            "<? echo 42; ?>",
            "<?style color?>",
        ] {
            fs::write(&asset, bytes).unwrap();
            assert!(read(&asset).is_err());
        }
        fs::write(&asset, "private").unwrap();
        assert_eq!(read(&asset).unwrap(), b"private");
        fs::hard_link(&asset, dir.path().join("private.key")).unwrap();
        assert!(read(&asset).is_err());
    }
}

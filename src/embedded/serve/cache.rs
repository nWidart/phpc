use super::{App, preflight, web};
use crate::embedded::sdk;
use crate::{Result, digest, project::Project};
use sha2::{Digest, Sha256};
use std::env;
use std::fs::{self, File};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};

fn directory(app: &App) -> Result<PathBuf> {
    let base = env::var_os("XDG_CACHE_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".cache")))
        .ok_or("set XDG_CACHE_HOME to a private cache directory")?;
    let dir = base
        .join("phpc-serve")
        .join(digest(app.root.as_os_str().as_encoded_bytes()));
    let remedy = "set XDG_CACHE_HOME to a writable private absolute directory outside the project";
    if !dir.is_absolute()
        || dir
            .components()
            .any(|c| c == std::path::Component::ParentDir)
    {
        return Err(remedy.into());
    }
    let ancestor = dir.ancestors().find(|p| p.exists()).ok_or(remedy)?;
    if ancestor
        .canonicalize()?
        .join(dir.strip_prefix(ancestor)?)
        .starts_with(&app.root)
    {
        return Err(remedy.into());
    }
    fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(&dir)
        .map_err(|e| format!("{e}, {remedy}"))?;
    for path in [&dir, dir.parent().unwrap()] {
        let meta = path.symlink_metadata()?;
        if !meta.is_dir() || meta.uid() != unsafe { libc::geteuid() } || meta.mode() & 0o077 != 0 {
            return Err(remedy.into());
        }
    }
    Ok(dir.canonicalize()?)
}

// Length-prefix every name and value, including absolute tool and project paths.
#[derive(Default)]
struct Key(Sha256);

impl Key {
    fn bytes(&mut self, data: &[u8]) {
        self.0.update(data.len().to_le_bytes());
        self.0.update(data);
    }

    fn file(&mut self, path: &Path) -> Result<()> {
        self.bytes(path.as_os_str().as_encoded_bytes());
        self.bytes(&fs::read(path)?);
        Ok(())
    }

    fn tree(&mut self, path: &Path) -> Result<()> {
        let mut files = fs::read_dir(path)?.collect::<std::io::Result<Vec<_>>>()?;
        files.sort_by_key(|e| e.file_name());
        for entry in files {
            if entry.file_type()?.is_dir() {
                self.tree(&entry.path())?;
            } else {
                self.file(&entry.path())?;
            }
        }
        Ok(())
    }

    fn inputs(app: &App, project: &Project, sdk: &Path, library: &Path) -> Result<String> {
        let mut key = Self::default();
        for arg in app.build_args() {
            key.bytes(arg.as_encoded_bytes());
        }
        if let Some(policy) = &app.options.policy {
            key.file(policy)?;
        }
        if sdk.join("sdk.json").is_file() {
            // toolchain verified every digest, including phpc and the archive.
            key.file(&sdk.join("sdk.json"))?;
        } else {
            key.file(&env::current_exe()?)?;
            key.file(library)?;
            for name in [
                "embedded.version",
                "bin/php",
                "bin/php-config",
                "libphpc.a",
                "modules.tsv",
            ] {
                key.file(&sdk.join(name))?;
            }
            key.tree(&sdk.join("include/php"))?;
            key.tree(&sdk.join("lib/php/extensions"))?;
        }
        key.bytes(&serde_json::to_vec(&project.native_packages)?);
        for file in &project.files {
            key.file(&app.root.join(file))?;
        }
        let lock = app.root.join("composer.lock");
        if lock.is_file() {
            key.file(&lock)?;
        }
        let stage = tempfile::tempdir()?;
        let mut manifests = Vec::new();
        let assets = web::Assets::collect(
            &app.public,
            stage.path(),
            "",
            std::iter::empty(),
            &mut manifests,
        )?;
        if app.options.trust && app.public.join("build/fonts-manifest.json").is_file() {
            manifests.push("build/fonts-manifest.json".into());
        }
        for path in assets
            .inputs()
            .chain(manifests.iter().map(|name| app.public.join(name)))
        {
            if path.canonicalize()? != path || path.metadata()?.nlink() != 1 {
                return Err("replace linked public assets with regular files".into());
            }
            key.file(&path)?;
        }
        Ok(format!("{:x}", key.0.finalize()))
    }
}

pub(super) fn resolve(app: &App, sdk: &Path, library: &Path) -> Result<PathBuf> {
    let dir = directory(app)?;
    // The OS releases this lock on interruption. Never replace a live image:
    // the supervisor re-execs its own path when replacing a failed worker.
    let lock = File::options()
        .create(true)
        .append(true)
        .custom_flags(libc::O_NOFOLLOW)
        .open(dir.join("lock"))?;
    lock.lock()?;
    let project = app.discover()?;
    preflight::check(app, &project, sdk)?;
    // A prepared template policy references external, hash-pinned PHP.
    // Revalidate those files even when the policy bytes are unchanged.
    let prepared = app.options.policy.is_some() && !app.options.trust;
    if prepared {
        preflight::audit(app, &project, sdk)?;
    }
    let key = Key::inputs(app, &project, sdk, library)
        .map_err(|e| format!("cannot read web inputs: {e}. Check SDK files and public assets"))?;
    let image = dir.join(&key);
    let site = image.join("site");
    if image.try_exists()? {
        if image.is_symlink()
            || site.is_symlink()
            || !site.is_file()
            || fs::read_to_string(image.join("sha256")).ok() != Some(digest(&fs::read(&site)?))
        {
            return Err(format!(
                "invalid cached build, stop its servers and remove {}",
                image.display()
            )
            .into());
        }
        eprintln!("phpc: reusing compiled web build");
        return Ok(site);
    }
    eprintln!("phpc: building web executable");
    if !prepared {
        preflight::audit(app, &project, sdk)?;
    }
    let pending = tempfile::Builder::new()
        .prefix("building-")
        .tempdir_in(&dir)?;
    let output = pending.path().join("site");
    app.build(&output)?;
    sdk::opcache(sdk, true)?;
    if key != Key::inputs(app, &app.discover()?, sdk, library)? {
        return Err("build inputs changed during compilation, restart phpc serve".into());
    }
    fs::write(pending.path().join("sha256"), digest(&fs::read(output)?))?;
    fs::rename(pending.path(), image)?;
    Ok(site)
}

#[test]
fn build_identity_tracks_content_but_ignores_runtime_state() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let sdk = root.join("sdk");
    let mut app = App {
        entry: root.join("public/index.php"),
        public: root.join("public"),
        root: root.clone(),
        options: Default::default(),
    };
    let mut project: Project = serde_json::from_value(serde_json::json!({
        "entry":"public/index.php", "files":["public/index.php","vendor/pkg/data","views/home.php"],
        "packages":[], "warnings":[], "extensions":{}, "required_code":[], "vendor_classes":[]
    }))
    .unwrap();
    let inputs = [
        "sdk/sdk.json",
        "composer.lock",
        "vendor/pkg/data",
        "public/index.php",
        "views/home.php",
        "public/build/manifest.json",
        "public/app.css",
    ];
    for path in inputs {
        fs::create_dir_all(root.join(path).parent().unwrap()).unwrap();
        fs::write(root.join(path), "A").unwrap();
    }
    let key = |app: &App, project: &Project| {
        Key::inputs(app, project, &sdk, &sdk.join("unused")).unwrap()
    };
    let original = key(&app, &project);
    assert!(project.native_packages.is_empty());
    project.native_packages.insert("demo/lib".into());
    assert_ne!(original, key(&app, &project));
    project.native_packages.clear();
    for path in inputs {
        fs::write(root.join(path), "B").unwrap();
        assert_ne!(original, key(&app, &project), "{path}");
        fs::write(root.join(path), "A").unwrap();
    }
    fs::write(root.join(".env"), "private").unwrap();
    app.options.port = Some(0);
    app.options.workers = Some(3);
    assert_eq!(original, key(&app, &project));
    app.options
        .settings
        .extend(["-d".into(), "precision=12".into()]);
    assert_ne!(original, key(&app, &project));
}

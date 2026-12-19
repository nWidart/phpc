// Preview is a client of build --web. Only the deployed supervisor announces
// readiness, manages workers and handles signals.
mod cache;
mod preflight;

use super::{toolchain, valid_setting, web};
use crate::{Result, project::Project};
use std::env;
use std::ffi::OsString;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const USAGE: &str = "phpc serve [--entry FILE] [--public-root DIR] [--trust-laravel] [--policy FILE] [-d name=value ...] [--port PORT] [--workers N]";

#[derive(Default)]
struct Options {
    entry: Option<PathBuf>,
    public: Option<PathBuf>,
    policy: Option<PathBuf>,
    trust: bool,
    settings: Vec<OsString>,
    port: Option<u16>,
    workers: Option<u8>,
}

impl Options {
    fn parse(args: &[OsString]) -> Result<Self> {
        let mut opts = Self::default();
        let mut args = args.iter();
        while let Some(flag) = args.next() {
            if flag == "--trust-laravel" && !opts.trust {
                opts.trust = true;
                continue;
            }
            let value = args
                .next()
                .filter(|v| !v.is_empty() && !v.as_encoded_bytes().starts_with(b"--"))
                .ok_or(USAGE)?;
            match flag.to_str() {
                Some("--entry") if opts.entry.is_none() => opts.entry = Some(value.into()),
                Some("--public-root") if opts.public.is_none() => opts.public = Some(value.into()),
                Some("--policy") if opts.policy.is_none() => opts.policy = Some(value.into()),
                Some("--port") if opts.port.is_none() => {
                    opts.port = Some(
                        value
                            .to_str()
                            .and_then(|v| v.parse().ok())
                            .ok_or("choose --port 0 to 65535")?,
                    )
                }
                Some("--workers") if opts.workers.is_none() => {
                    opts.workers = Some(
                        value
                            .to_str()
                            .and_then(|v| v.parse().ok())
                            .filter(|n| (1..=64).contains(n))
                            .ok_or("choose --workers 1 to 64")?,
                    )
                }
                Some("-d") => {
                    if !value
                        .to_str()
                        .and_then(|v| v.split_once('='))
                        .is_some_and(|(k, v)| valid_setting(k, v))
                    {
                        return Err("use a supported numeric embedded -d name=value setting".into());
                    }
                    opts.settings.extend([flag.clone(), value.clone()]);
                }
                _ => return Err(USAGE.into()),
            }
        }
        Ok(opts)
    }
}

struct App {
    root: PathBuf,
    entry: PathBuf,
    public: PathBuf,
    options: Options,
}

impl App {
    fn locate(options: Options) -> Result<Self> {
        let cwd = env::current_dir()?;
        let root = cwd
            .ancestors()
            .find(|dir| dir.join("composer.json").is_file())
            .ok_or("run phpc serve inside a Composer application with composer.json")?
            .to_owned();
        let public = root.join(options.public.as_deref().unwrap_or(Path::new("public")));
        let entry = if let Some(entry) = &options.entry {
            root.join(entry)
        } else {
            let index = public.join("index.php");
            let other = root.join("index.php");
            if options.public.is_none() && other.is_file() {
                if index.is_file() {
                    return Err(
                        "both public/index.php and index.php exist, select one with --entry".into(),
                    );
                }
                other
            } else {
                index
            }
        };
        if !entry.is_file()
            || entry.is_symlink()
            || entry.canonicalize()? != entry
            || !entry.starts_with(&root)
            || entry.extension().is_none_or(|s| s != "php")
        {
            return Err("expected an unlinked public/index.php, use --entry FILE relative to the Composer root".into());
        }
        let public = if options.public.is_some() {
            web::document_root(&root, &public)?;
            public.canonicalize()?
        } else {
            entry.parent().unwrap().to_owned()
        };
        Ok(Self {
            root,
            entry,
            public,
            options,
        })
    }

    fn discover(&self) -> Result<Project> {
        let project = crate::source::policy_include(self.options.policy.as_deref())
            .and_then(|include| crate::project::discover_web(&self.entry, &include))
            .map_err(|e| format!(
            "{e}. Check composer.json, run composer install in a separate clean checkout and regenerate maps with composer dump-autoload -o --no-plugins --no-scripts"
        ))?;
        if project.root != self.root {
            return Err(
                "nested Composer project: run phpc serve from the entry's own project".into(),
            );
        }
        Ok(project)
    }

    fn build_args(&self) -> Vec<OsString> {
        let mut args = self.options.settings.clone();
        if self.options.public.is_some() {
            args.extend(["--public-root".into(), self.public.clone().into_os_string()]);
        }
        args.push(
            if self.options.trust {
                "--trust-laravel"
            } else {
                "--composer"
            }
            .into(),
        );
        if let Some(policy) = &self.options.policy {
            args.extend(["--policy".into(), policy.clone().into_os_string()]);
        }
        args.push(self.entry.clone().into_os_string());
        args
    }

    fn build(&self, output: &Path) -> Result<()> {
        // Never forward runtime secrets to the builder or relay arbitrary
        // provider output (even a failed boot may have printed credentials).
        let mut build = Command::new(env::current_exe()?);
        build.env_clear();
        for key in [
            "PATH",
            "PHPC_EMBED_RUNTIME",
            "PHPC_SERVER_LIB",
            "PHPC_NATIVE_VENDOR",
        ] {
            if let Some(value) = env::var_os(key) {
                build.env(key, value);
            }
        }
        let status = build
            .args(["build", "--web"])
            .args(self.build_args())
            .arg("-o")
            .arg(output)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()?;
        if !status.success() {
            return Err("web build failed. Check the C toolchain and application boot, then reproduce with phpc build --web in a private terminal without runtime secrets".into());
        }
        Ok(())
    }
}

pub fn serve(args: &[OsString]) -> Result<()> {
    if args == ["--help"] {
        println!(
            "{USAGE}\nRun inside a Composer project. Only --trust-laravel permits booting a staging copy to prepare Blade."
        );
        return Ok(());
    }
    let app = App::locate(Options::parse(args)?)?;
    // toolchain can re-exec with the SDK first on PATH. Do it before locking.
    let (runtime, _) = toolchain(true).map_err(|e| {
        format!("{e}. Use the matching phpc SDK binary or check PHPC_EMBED_RUNTIME")
    })?;
    let library = web::library(&runtime)?;
    let site = cache::resolve(&app, &runtime, &library)?;
    let mut server = Command::new(site);
    server.args([
        "--host",
        "127.0.0.1",
        "--port",
        &app.options.port.unwrap_or(8000).to_string(),
        "--workers",
        &app.options.workers.unwrap_or(2).to_string(),
    ]);
    Err(server.exec().into())
}

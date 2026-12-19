#[cfg(unix)]
mod managed;
#[cfg(unix)]
pub use managed::compile;

use crate::Result;
use std::ffi::OsString;
use std::fs;
use std::io::{ErrorKind, Write};
use std::path::Path;

fn pin<'a>(manifest: &'a str, role: &str) -> Result<&'a str> {
    let mut entries = manifest.lines().filter_map(|line| {
        let (key, value) = line.split_once('=')?;
        (key == role).then_some(value)
    });
    let image = entries.next().unwrap_or_default();
    let prefix = format!("ghcr.io/nwidart/phpc-{role}@sha256:");
    let digest = image.strip_prefix(&prefix).unwrap_or_default();
    if entries.next().is_some()
        || digest.len() != 64
        || !digest
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
    {
        return Err(format!("expected one {role}={prefix}<digest> in phpc-web-images.txt").into());
    }
    Ok(image)
}

fn write_starter(files: &[(&str, &str)]) -> Result<()> {
    // A Dockerfile-specific ignore file overrides the starter's exclusions.
    // Avoid silently shadowing another Compose project in the same directory.
    let mut conflicts = Vec::new();
    for name in [
        "Dockerfile.dockerignore",
        "compose.yml",
        "docker-compose.yml",
        "docker-compose.yaml",
    ] {
        match fs::symlink_metadata(name) {
            Err(e) if e.kind() == ErrorKind::NotFound => {}
            Err(e) => return Err(format!("{name}: {e}").into()),
            Ok(_) => conflicts.push(name),
        }
    }
    // Check the whole set before creating anything. Never follow a symlink,
    // including a dangling one, or truncate a file created after this check.
    let mut missing = Vec::new();
    for &(name, contents) in files {
        match fs::symlink_metadata(name) {
            Err(e) if e.kind() == ErrorKind::NotFound => missing.push((name, contents)),
            Err(e) => return Err(format!("{name}: {e}").into()),
            Ok(meta)
                if meta.is_file()
                    && meta.len() == contents.len() as u64
                    && fs::read(name)? == contents.as_bytes() => {}
            Ok(_) => conflicts.push(name),
        }
    }
    if !conflicts.is_empty() {
        return Err(format!(
            "conflicting files: {}. Nothing changed. Generate in an empty directory and compare",
            conflicts.join(", ")
        )
        .into());
    }
    for (name, contents) in missing {
        fs::File::create_new(name)
            .and_then(|mut file| file.write_all(contents.as_bytes()))
            .map_err(|e| format!("cannot create {name}: {e}"))?;
        println!("created {name}");
    }
    println!(
        "Review the build and .dockerignore. Ignore .env.docker in Git and configure it before docker compose up --build --wait."
    );
    Ok(())
}

pub fn init(args: &[OsString]) -> Result<()> {
    let laravel = args.first().is_some_and(|s| s == "--trust-laravel");
    let manifest;
    let (builder, runtime) = match &args[usize::from(laravel)..] {
        [flag] if flag == "--local" => ("phpc-builder:local", "phpc-runtime:local"),
        args => {
            let path = match args {
                [] => Path::new("../phpc-web-images.txt"),
                [flag, file] if flag == "--images" => Path::new(file),
                _ => {
                    return Err(
                        "usage: phpc init --docker [--trust-laravel] [--images FILE | --local]"
                            .into(),
                    );
                }
            };
            manifest = fs::read_to_string(path).map_err(|e| {
                format!("{}: {e}. Supply --images FILE from a trusted release or --local for a locally built pair", path.display())
            })?;
            (pin(&manifest, "builder")?, pin(&manifest, "runtime")?)
        }
    };
    let mut example = include_str!("docker/env.example").to_owned();
    let (frontend, assets, mode) = if laravel {
        example.push_str(include_str!("docker/laravel.env.example"));
        (
            include_str!("docker/frontend"),
            "COPY --from=frontend /build/public/build/ public/build/\n",
            "--trust-laravel",
        )
    } else {
        ("", "", "--composer")
    };
    let dockerfile = include_str!("docker/Dockerfile")
        .replace("@builder@", builder)
        .replace("@runtime@", runtime)
        .replace("@frontend@", frontend)
        .replace("@assets@", assets)
        .replace("@mode@", mode);

    write_starter(&[
        ("Dockerfile", dockerfile.as_str()),
        (".dockerignore", include_str!("docker/ignore")),
        ("compose.yaml", include_str!("docker/compose.yaml")),
        (".env.docker.example", example.as_str()),
    ])
}

use sha2::{Digest, Sha256};
use std::fs;
use std::path::Path;
use std::process::{Command, Output};

fn init(root: &Path, args: &[&str], success: bool) -> Output {
    let output = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(root)
        .env("PATH", "")
        .args(["init", "--docker"])
        .args(args)
        .output()
        .unwrap();
    assert_eq!(output.status.success(), success, "{output:?}");
    output
}

// Hash fixture bytes to exercise the manifest grammar without registry access.
fn reference(role: &str) -> String {
    format!(
        "ghcr.io/nwidart/phpc-{role}@sha256:{:x}",
        Sha256::digest(role)
    )
}

#[test]
fn both_starters_use_the_release_indexes_and_regenerate_missing_files() {
    let temp = tempfile::tempdir().unwrap();
    let builder = reference("builder");
    let runtime = reference("runtime");
    fs::write(
        temp.path().join("phpc-web-images.txt"),
        format!("builder-linux-arm64=unused\nbuilder={builder}\nruntime={runtime}\n"),
    )
    .unwrap();
    for laravel in [false, true] {
        let root = temp
            .path()
            .join(if laravel { "laravel" } else { "composer" });
        fs::create_dir(&root).unwrap();
        let args: &[&str] = if laravel {
            &["--trust-laravel", "--images", "../phpc-web-images.txt"]
        } else {
            &[]
        };
        init(&root, args, true);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 4);
        let file = fs::read_to_string(root.join("Dockerfile")).unwrap();
        assert!(file.starts_with(&format!("FROM {builder} AS dependencies\n")));
        assert!(file.contains(&format!("FROM {runtime}\n")));
        assert!(!file.contains(":local"));
        assert_eq!(file.contains("npm ci"), laravel);
        assert_eq!(file.contains("--trust-laravel"), laravel);
        assert_eq!(file.contains("--composer"), !laravel);
        if laravel {
            assert!(file.find("npm run build").unwrap() < file.find("phpc build --web").unwrap());
        }
        let example = fs::read_to_string(root.join(".env.docker.example")).unwrap();
        assert_eq!(example.contains("APP_KEY=\n"), laravel);
        let ignore = root.join(".dockerignore");
        let original = fs::read_to_string(&ignore).unwrap();
        assert!(original.lines().any(|line| line == "**/.env*"));
        assert!(
            !String::from_utf8(init(&root, args, true).stdout)
                .unwrap()
                .contains("created ")
        );
        fs::remove_file(&ignore).unwrap();
        init(&root, args, true);
        assert_eq!(fs::read_to_string(ignore).unwrap(), original);
    }
}

#[test]
fn conflicts_block_the_whole_set_and_leave_data_alone() {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path();
    for name in [
        "compose.yaml",
        ".env.docker.example",
        ".env.docker",
        ".env",
        ".gitignore",
        "state.sqlite",
    ] {
        fs::write(root.join(name), "private").unwrap();
    }
    let output = init(root, &["--local"], false);
    let error = String::from_utf8(output.stderr).unwrap();
    assert!(error.contains("compose.yaml") && error.contains(".env.docker.example"));
    assert!(!error.contains("private"));
    assert!(!root.join("Dockerfile").exists() && !root.join(".dockerignore").exists());
    for name in ["compose.yaml", ".env.docker.example"] {
        let path = root.join(name);
        assert_eq!(fs::read_to_string(&path).unwrap(), "private");
        fs::remove_file(path).unwrap();
    }
    init(root, &["--local"], true);
    init(root, &["--trust-laravel", "--local"], false);
    for name in [".env.docker", ".env", ".gitignore", "state.sqlite"] {
        assert_eq!(fs::read_to_string(root.join(name)).unwrap(), "private");
    }
}

#[test]
#[cfg(unix)]
fn never_follow_dangling_or_identical_symlinks() {
    use std::os::unix::fs::symlink;
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path();
    let target = root.join("target");
    symlink(&target, root.join("compose.yaml")).unwrap();
    init(root, &["--local"], false);
    assert!(!target.exists());
    fs::write(&target, include_str!("../src/docker/compose.yaml")).unwrap();
    init(root, &["--local"], false);
    assert!(!root.join("Dockerfile").exists());
}

#[test]
fn missing_ambiguous_or_unpinned_images_fail_before_writing() {
    let temp = tempfile::tempdir().unwrap();
    let app = temp.path().join("app");
    fs::create_dir(&app).unwrap();
    init(&app, &[], false);
    init(&app, &["--local", "--force"], false);
    let builder = reference("builder");
    let runtime = reference("runtime");
    for extra in [
        String::new(),
        format!("runtime={runtime}\nruntime={runtime}"),
        format!("runtime={builder}"),
        "runtime=ghcr.io/nwidart/phpc-runtime:latest".into(),
        format!("runtime={runtime} AS injected"),
    ] {
        fs::write(
            temp.path().join("phpc-web-images.txt"),
            format!("builder={builder}\n{extra}"),
        )
        .unwrap();
        init(&app, &[], false);
    }
    assert_eq!(fs::read_dir(app).unwrap().count(), 0);
}

#[test]
fn existing_project_or_ignore_override_requires_manual_review() {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path();
    for name in [
        "Dockerfile.dockerignore",
        "compose.yml",
        "docker-compose.yaml",
        "docker-compose.yml",
    ] {
        fs::write(root.join(name), "existing").unwrap();
        let output = init(root, &["--local"], false);
        assert!(String::from_utf8(output.stderr).unwrap().contains(name));
        assert_eq!(fs::read_dir(root).unwrap().count(), 1);
        fs::remove_file(root.join(name)).unwrap();
    }
}

//! Single-file Linux builds. Neither the source tree nor an output directory
//! is mounted into the container. Only the script and executable cross stdio.
use crate::{Result, digest, vm};
use std::ffi::OsString;
use std::fs::{self, File};
use std::io::{ErrorKind, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::process::{Command, Stdio};

// The released SDK inside this image controls compilation, independently of
// the host CLI. Update the quickstart and runtime smoke test with this pin.
const IMAGES: &str = include_str!("v0.1.0.txt");
const USAGE: &str = "usage: phpc compile --docker [--offline] <script.php> -o <new-executable>";
const BUILD: &str = r#"
cd /tmp
mkdir src
cat > "src/$1"
test "$(wc -c < "src/$1")" = "$2" || { echo 'Incomplete PHP input' >&2; exit 1; }
phpc compile "src/$1" -o program >build.log || { rc=$?; cat build.log >&2; exit "$rc"; }
cat program
sha256sum < program
"#;

pub fn compile(args: &[OsString]) -> Result<()> {
    let offline = args.first().is_some_and(|s| s == "--offline");
    let [input, flag, output] = &args[usize::from(offline)..] else {
        return Err(USAGE.into());
    };
    if flag != "-o" || input.to_string_lossy().starts_with('-') || output.is_empty() {
        return Err(USAGE.into());
    }
    let input = Path::new(input);
    let output = Path::new(output);
    let (platform, machine) = match std::env::consts::ARCH {
        "x86_64" => ("linux/amd64", 62),
        "aarch64" => ("linux/arm64", 183),
        _ => return Err("Docker builds require an amd64 or arm64 client".into()),
    };
    let builder = super::pin(IMAGES, "builder")?;
    let name = vm::module_name(
        input.file_name().and_then(|s| s.to_str()).ok_or(USAGE)?,
        false,
    )?;
    if !input.is_file() {
        return Err(format!("expected a readable script: {}", input.display()).into());
    }
    let file = File::open(input).map_err(|e| format!("cannot read {}: {e}", input.display()))?;
    let size = file.metadata()?.len();
    match output.symlink_metadata() {
        Err(e) if e.kind() == ErrorKind::NotFound => {}
        Err(e) => return Err(format!("cannot check {}: {e}", output.display()).into()),
        Ok(_) => return Err(format!("output already exists: {}", output.display()).into()),
    }
    let parent = output
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let mut pending = tempfile::NamedTempFile::new_in(parent)
        .map_err(|e| format!("cannot create {}: {e}", output.display()))?;

    eprintln!("Building for {platform} with the phpc v0.1.0 Docker builder");
    let result = Command::new("docker")
        .args([
            "run",
            "--rm",
            "--interactive",
            "--platform",
            platform,
            if offline {
                "--pull=never"
            } else {
                "--pull=missing"
            },
            "--network=none",
            "--read-only",
            "--tmpfs",
            "/tmp:exec,nosuid,nodev",
            "--user=10001:10001",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            builder,
            "sh",
            "-ec",
            BUILD,
            "sh",
            name,
        ])
        .arg(size.to_string())
        .stdin(file)
        .stderr(Stdio::inherit())
        .output()
        .map_err(|e| format!("cannot run docker: {e}. Install Docker or use the local SDK"))?;
    if !result.status.success() {
        let hint = match (result.status.code(), offline) {
            (Some(125), true) => {
                " Check Docker and cache the builder by running without --offline."
            }
            (Some(125), false) => " Check Docker and access to ghcr.io.",
            _ => "",
        };
        return Err(format!("Docker build failed ({}).{hint}", result.status).into());
    }

    // Reject a short transfer, stray stdout or a different target before
    // publishing anything. sha256sum on stdin appends "<hex>  -\n".
    let bytes = result.stdout;
    let (elf, trailer) = bytes.split_at(bytes.len().saturating_sub(68));
    if !elf.starts_with(b"\x7fELF\x02\x01")
        || elf.len() < 64
        || !matches!(u16::from_le_bytes([elf[16], elf[17]]), 2 | 3)
        || u16::from_le_bytes([elf[18], elf[19]]) != machine
        || trailer != format!("{}  -\n", digest(elf)).as_bytes()
    {
        return Err(format!("invalid or incomplete {platform} executable from Docker").into());
    }
    pending.write_all(elf)?;
    pending
        .as_file()
        .set_permissions(fs::Permissions::from_mode(0o700))?;
    pending.persist_noclobber(output)?;
    println!("Built {platform} executable {}", output.display());
    Ok(())
}

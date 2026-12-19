// Build a host-architecture Mach-O. rustc embeds the staged files in signed,
// read-only data, so no trailer or external archive utility is needed.
use crate::{Result, backend::Target, extensions::Selection, launch, macos_runtime, vm};
use sha2::{Digest, Sha256};
use std::ffi::OsString;
use std::fmt::Write;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

fn stage_runtime(dir: &Path, extensions: &Selection) -> Result<()> {
    fs::create_dir(dir)?;
    let probe = Command::new("php")
        .args(["-n", "-r", r#"echo json_encode([PHP_BINARY, ini_get('extension_dir').'/opcache.so'], JSON_THROW_ON_ERROR);"#])
        .output()?;
    if !probe.status.success() {
        return Err("cannot locate the PHP runtime".into());
    }
    let [php, opcache]: [PathBuf; 2] = serde_json::from_slice(&probe.stdout)?;
    macos_runtime::stage(&php, Some(&opcache), dir, extensions)?;
    crate::extensions::probe(
        &dir.join("php"),
        dir,
        &extensions.shared,
        &extensions.required,
    )
}

use crate::packaging::{compress, strict_plan};

const BLOCK: usize = 256 * 1024;

pub fn block_hashes(bytes: &[u8]) -> Vec<u8> {
    bytes.chunks(BLOCK).flat_map(Sha256::digest).collect()
}

fn embed(
    root: &Path,
    source: &mut String,
    hash: &mut Sha256,
    name: &str,
    path: &str,
) -> Result<()> {
    let bytes = fs::read(root.join(path))?;
    let digest: [u8; 32] = Sha256::digest(&bytes).into();
    hash.update(name.as_bytes());
    hash.update([0]);
    hash.update(digest);
    // The launcher needs the original index. The archive is already compressed.
    if !matches!(path, "modules.bin" | "modules.idx")
        && let Some(packed) = compress(&bytes)?
    {
        let file = format!("packed/{}", source.len());
        let hashes = block_hashes(&bytes);
        fs::write(root.join(&file), packed)?;
        writeln!(
            source,
            "({name:?}, include_bytes!({file:?}), Some(({}, &{hashes:?}))),",
            bytes.len()
        )?;
    } else {
        writeln!(source, "({name:?}, include_bytes!({path:?}), None),")?;
    }
    Ok(())
}

fn payload(
    root: &Path,
    entry: &str,
    id: Option<&str>,
    project_vm: bool,
    shared: &[String],
    files: impl Iterator<Item = String>,
) -> Result<String> {
    fs::create_dir(root.join("packed"))?;
    let runtime = root.join("runtime");
    let mut names = fs::read_dir(&runtime)?
        .map(|file| file.map(|f| f.file_name()))
        .collect::<std::io::Result<Vec<_>>>()?;
    names.sort();
    let mut hash = Sha256::new();
    // A single static allocation keeps the VM index lookup and the project
    // verifier from embedding separate copies of the archive.
    let mut source = format!("const BLOCK: usize = {BLOCK};\nstatic RUNTIME: &[FileData] = &[\n");
    for name in names {
        let path = runtime.join(&name);
        let name = name.to_str().ok_or("invalid runtime filename")?;
        if !fs::symlink_metadata(&path)?.is_file() {
            return Err(format!("expected a regular file: {name}").into());
        }
        embed(
            root,
            &mut source,
            &mut hash,
            name,
            &format!("runtime/{name}"),
        )?;
    }
    writeln!(
        source,
        "];\nconst RUNTIME_CACHE: &str = \"phpc-runtime-{:x}\";",
        hash.finalize()
    )?;
    writeln!(source, "const SHARED: &[&str] = &{shared:?};")?;
    writeln!(source, "const ID: Option<&str> = {id:?};")?;
    writeln!(source, "const PROJECT_VM: bool = {project_vm};")?;
    writeln!(source, "const ENTRY: &str = {entry:?};")?;
    let native_hash = crate::digest(&fs::read(root.join("native.so"))?);
    writeln!(
        source,
        "const NATIVE_CACHE: &str = \"phpc-native-{native_hash}\";"
    )?;
    source.push_str("static APP: &[FileData] = &[\n");
    let mut hash = Sha256::new();
    for file in files {
        embed(root, &mut source, &mut hash, &file, &file)?;
    }
    writeln!(
        source,
        "];\nconst PROJECT_CACHE: &str = \"phpc-project-{:x}\";",
        hash.finalize()
    )?;
    if project_vm {
        source.push_str("static MODULE_HASHES: &[u8] = include_bytes!(\"modules.sha256\");\n");
    } else {
        source.push_str("static MODULE_HASHES: &[u8] = &[];\n");
    }
    Ok(source)
}

pub fn composer(
    entry: &Path,
    output: &Path,
    project_vm: bool,
    laravel: crate::laravel::Mode,
    extensions: &Selection,
    strict: bool,
    policy: Option<&Path>,
) -> Result<()> {
    // Only the source-free build accepts a policy, so only it adds paths.
    let include = crate::source::policy_include(policy)?;
    let project = crate::project::discover_with(entry, extensions, &include)?;
    executable(output, |root| {
        let target = if project_vm {
            Target::Vm
        } else {
            Target::Reusable
        };
        let namespace = project.stage(root, target, laravel)?;
        let plan = if strict {
            let plan = strict_plan(&project, root, policy)?;
            Some(plan)
        } else {
            None
        };
        stage_runtime(&root.join("runtime"), extensions)?;
        let mut files = Vec::new();
        let mut id = None;
        if project_vm {
            let (system, modules) = vm::compile_project(
                root,
                &namespace,
                &project,
                &extensions.shared,
                plan.as_ref(),
            )?;
            if let Some(plan) = plan {
                // Both the executable and the virtual namespace are allowlists.
                // Excluded paths must never leak through either representation.
                let names = plan
                    .modules
                    .iter()
                    .chain(&plan.resources)
                    .map(String::as_str);
                crate::launch::paths(root, names)?;
                files.extend(plan.resources.iter().map(|name| format!("app/{name}")));
                files.push("paths.idx".into());
                println!(
                    "{} resources, {} explicitly excluded",
                    plan.resources.len(),
                    plan.excluded.len()
                );
            } else {
                files.extend(
                    project
                        .files
                        .iter()
                        .filter(|name| !modules.contains(*name))
                        .map(|name| format!("app/{name}")),
                );
            }
            files.extend(["modules.bin".into(), "modules.idx".into()]);
            id = Some(system);
        } else {
            files.extend(project.files.iter().map(|name| format!("app/{name}")));
        }
        payload(
            root,
            &project.entry,
            id.as_deref(),
            project_vm,
            &extensions.shared,
            files.into_iter(),
        )
    })
}

pub fn build(
    entry: &Path,
    output: &Path,
    modules: &[OsString],
    extensions: &Selection,
) -> Result<()> {
    executable(output, |root| {
        let runtime = root.join("runtime");
        stage_runtime(&runtime, extensions)?;
        // Generate the file cache with exactly the binaries that will read it.
        let app = vm::compile(entry, modules, root, None, None, || {
            launch::loader(
                &runtime.join("php"),
                &runtime.join("opcache.so"),
                root,
                &root.join("native.so"),
                &runtime,
                &extensions.shared,
            )
        })?;
        payload(
            root,
            &app.entry,
            Some(&app.system_id),
            false,
            &extensions.shared,
            app.modules
                .keys()
                .map(|name| format!("{}/__phpc__/{name}.bin", app.system_id)),
        )
    })
}

fn executable(output: &Path, prepare: impl FnOnce(&Path) -> Result<String>) -> Result<()> {
    if output.try_exists()? {
        return Err(format!("output already exists: {}", output.display()).into());
    }
    let dir = tempfile::tempdir_in(output.parent().ok_or("missing output name")?)?;
    let root = dir.path().canonicalize()?;
    fs::write(root.join("payload.rs"), prepare(&root)?)?;
    fs::write(root.join("launch.rs"), include_str!("launch.rs"))?;
    fs::write(root.join("launcher.rs"), include_str!("launcher.rs"))?;
    let status = Command::new("rustc")
        .current_dir(&root)
        .args([
            "--edition=2024",
            "-O",
            "-C",
            "strip=symbols",
            "-C",
            "codegen-units=1",
            "launcher.rs",
            "-o",
            "application",
        ])
        .status()?;
    if !status.success() {
        return Err("failed to compile standalone launcher".into());
    }
    // Publish only the completed executable, with no overwrite race.
    fs::hard_link(root.join("application"), output)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn use_raw_storage_when_compression_would_expand_the_record() {
        assert!(compress(&[]).unwrap().is_none());
        assert!(compress(&[0; 255]).unwrap().is_none());
        let all_bytes: Vec<u8> = (0..=255).collect();
        assert!(compress(&all_bytes).unwrap().is_none());
        assert!(compress(&[0; 256]).unwrap().unwrap().len() < 256);
    }
}

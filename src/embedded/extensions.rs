// One registry for both the bytecode producer and the linked program.
// Changing even an unused extension can change the Zend system ID.
use crate::Result;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

pub fn link(cmd: &mut Command, runtime: &Path) -> Result<()> {
    cmd.arg(runtime.join("libphpc.a"));
    #[cfg(target_os = "macos")]
    cmd.args([
        "-lresolv",
        "-liconv",
        "-lxml2",
        "-lsqlite3",
        "-lz",
        "-Wl,-dead_strip_dylibs",
    ]);
    #[cfg(target_os = "linux")]
    cmd.args([
        "-Wl,--as-needed",
        "-lxml2",
        "-lssl",
        "-lcrypto",
        "-lonig",
        "-lsqlite3",
        "-lz",
        "-lm",
        "-ldl",
        "-lpthread",
    ]);
    // Keep old CLI-only installs usable without libcurl headers/link inputs.
    let registry = runtime.join("modules.tsv");
    if registry.try_exists()?
        && fs::read_to_string(registry)?
            .lines()
            .any(|line| line.starts_with("curl\t"))
    {
        cmd.arg("-lcurl");
    }
    Ok(())
}

pub fn select(
    runtime: &Path,
    root: &Path,
    files: &[PathBuf],
    requirements: &BTreeMap<String, Vec<String>>,
    manual: &[&str],
    auto: bool,
) -> Result<Option<BTreeSet<String>>> {
    let input = serde_json::to_vec(&(files, requirements, manual))?;
    let mut child = Command::new(runtime.join("bin/php"))
        .args([
            "-n",
            "-d",
            "display_errors=stderr",
            "-r",
            include_str!("extensions.php")
                .strip_prefix("<?php")
                .unwrap(),
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    let written = child.stdin.take().unwrap().write_all(&input);
    let output = child.wait_with_output()?;
    if !output.status.success() || !output.stderr.is_empty() {
        return Err(format!(
            "extension scan failed: {}",
            String::from_utf8_lossy(&output.stderr)
        )
        .into());
    }
    written?;
    let (selected, dynamic_pdo): (BTreeSet<String>, Option<Vec<String>>) =
        serde_json::from_slice(&output.stdout)?;
    if let Some(drivers) = dynamic_pdo {
        let linked: Vec<_> = drivers
            .iter()
            .filter(|driver| !auto || selected.contains(&format!("pdo_{driver}")))
            .collect();
        eprintln!(
            "phpc: dynamic PDO driver, SDK has {drivers:?}, linking {linked:?}. Verify the deployment DSN and use --auto-extensions --extension pdo_<driver> to pin a driver"
        );
    }
    if !auto {
        return Ok(None);
    }
    let table = fs::read_to_string(runtime.join("modules.tsv"))
        .map_err(|e| format!("rebuild the SDK with extension selection support: {e}"))?;
    let mut source = String::from("#include <php.h>\n#include <php_main.h>\n");
    let mut entries = Vec::new();
    for row in table.lines() {
        let (name, symbol) = row.split_once('\t').ok_or("invalid SDK registry")?;
        if selected.contains(name) {
            if !symbol
                .bytes()
                .all(|c| c == b'_' || c.is_ascii_alphanumeric())
            {
                return Err("invalid SDK module symbol".into());
            }
            source.push_str(&format!("extern zend_module_entry {symbol};\n"));
            entries.push(format!("&{symbol}"));
        }
    }
    if entries.len() != selected.len() {
        return Err("extension set does not match SDK registry".into());
    }
    source.push_str(&format!("PHPAPI int php_register_internal_extensions(void) {{\nzend_module_entry *modules[] = {{{}}};\nreturn php_register_extensions(modules, {});\n}}\n", entries.join(","), entries.len()));
    fs::write(root.join("selected.c"), source)?;
    Ok(Some(selected))
}

pub fn producer(
    runtime: &Path,
    root: &Path,
    selected: Option<BTreeSet<String>>,
    web: bool,
) -> Result<PathBuf> {
    if !web && selected.is_none() {
        return Ok(runtime.join("bin/php"));
    }
    let producer = root.join("producer");
    let mut cc = Command::new("cc");
    let includes = crate::backend::includes()?;
    cc.current_dir(root).args(&includes);
    if selected.is_some() {
        // Both links need the exact same registry. Compile it once in the
        // private build directory, never across invocations or SDKs.
        if !crate::backend::run_cc(Command::new("cc").current_dir(root).args(&includes).args([
            "-O2",
            "-c",
            "selected.c",
            "-o",
            "selected.o",
        ]))? {
            return Err("cannot compile embedded PHP extension registry".into());
        }
        cc.arg("selected.o");
    }
    if web {
        fs::write(root.join("profile.h"), include_str!("web/profile.h"))?;
        fs::write(root.join("producer.c"), include_str!("web/producer.c"))?;
        cc.arg("producer.c");
    } else {
        cc.arg(runtime.join("producer.o"));
    }
    #[cfg(target_os = "linux")]
    cc.arg("-rdynamic");
    link(&mut cc, runtime)?;
    if !crate::backend::run_cc(cc.arg("-o").arg(&producer))? {
        return Err("cannot link embedded PHP producer".into());
    }
    let modules = loaded(&producer)?;
    let Some(selected) = selected else {
        if modules != loaded(&runtime.join("bin/php"))? {
            return Err("unexpected full PHP extension registry".into());
        }
        return Ok(producer);
    };
    let mut loaded: BTreeSet<String> = modules.into_iter().collect();
    loaded.remove("core");
    if loaded != selected {
        return Err(
            format!("unexpected PHP extensions: wanted {selected:?}, loaded {loaded:?}").into(),
        );
    }
    println!(
        "Selected PHP extensions: {}",
        selected.into_iter().collect::<Vec<_>>().join(", ")
    );
    Ok(producer)
}

pub(super) fn loaded(bin: &Path) -> Result<Vec<String>> {
    let probe = Command::new(bin)
        .args([
            "-n",
            "-r",
            r#"
if (PHP_VERSION !== '8.4.29' || PHP_ZTS || PHP_DEBUG) exit(1);
echo json_encode(array_map('strtolower', get_loaded_extensions()));
"#,
        ])
        .output()?;
    if !probe.status.success() || !probe.stderr.is_empty() {
        return Err(format!(
            "embedded PHP startup failed, check PHP 8.4.29 NTS and system libraries: {}",
            String::from_utf8_lossy(&probe.stderr)
        )
        .into());
    }
    Ok(serde_json::from_slice(&probe.stdout)?)
}

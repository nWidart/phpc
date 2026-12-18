use super::{Inventory, Project, Result};
use serde::Deserialize;
use std::{collections::BTreeMap, fs, path::Path};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Chunk {
    file: String,
    #[serde(default)]
    css: Vec<String>,
    #[serde(default)]
    assets: Vec<String>,
    #[serde(default)]
    imports: Vec<String>,
    #[serde(default)]
    dynamic_imports: Vec<String>,
}

pub(super) fn check(project: &Project, root: &Path, inventory: &mut Inventory) -> Result<()> {
    let Inventory {
        plan,
        blade,
        assets,
        resources,
    } = inventory;
    const MANIFEST: &str = "public/build/manifest.json";
    let manifest = root.join("app").join(MANIFEST);
    let chunks: BTreeMap<String, Chunk> = if manifest.is_file() {
        serde_json::from_slice(&fs::read(manifest)?)
            .map_err(|e| format!("invalid {MANIFEST}: {e}"))?
    } else {
        BTreeMap::new()
    };
    for name in blade.keys().filter(|p| !p.starts_with("vendor/")) {
        let view = fs::read_to_string(project.root.join(name))?;
        for (index, _) in view.match_indices("@vite") {
            if view[..index].ends_with('@') {
                continue;
            }
            let Some(args) = view[index + 5..].trim_start().strip_prefix('(') else {
                continue;
            };
            if chunks.is_empty() {
                plan.blocked.insert(
                    MANIFEST.into(),
                    format!("missing Vite build for {name}, run npm run build"),
                );
                break;
            }
            // Only literal entry points in the default directory can be checked passively.
            let args = args
                .split(')')
                .next()
                .unwrap()
                .trim()
                .trim_start_matches('[')
                .trim_end_matches(']');
            for value in args.split(',') {
                let value = value.trim();
                if let Some(key) = value
                    .strip_prefix('\'')
                    .and_then(|s| s.strip_suffix('\''))
                    .or_else(|| value.strip_prefix('"').and_then(|s| s.strip_suffix('"')))
                    && !chunks.contains_key(key)
                {
                    plan.blocked.insert(
                        format!("{MANIFEST}: {key}"),
                        format!("missing Vite entry for {name}"),
                    );
                }
            }
        }
    }
    for (key, chunk) in &chunks {
        for import in chunk.imports.iter().chain(&chunk.dynamic_imports) {
            if !chunks.contains_key(import) {
                plan.blocked.insert(
                    format!("{MANIFEST}: {import}"),
                    format!("missing Vite import for {key}"),
                );
            }
        }
        for file in std::iter::once(&chunk.file)
            .chain(&chunk.css)
            .chain(&chunk.assets)
        {
            if !assets.contains(&format!("build/{file}")) {
                plan.blocked.insert(
                    format!("public/build/{file}"),
                    format!("missing or unsupported Vite asset for {key}"),
                );
            }
        }
    }

    // Laravel 13's @fonts reads CSS through PHP as well as linking public fonts.
    let fonts = "build/fonts-manifest.json";
    if project.root.join("public").join(fonts).is_file() {
        assets.copy_private(fonts, "public/", root, resources)?;
        let data: serde_json::Value =
            serde_json::from_slice(&fs::read(root.join("app/public").join(fonts))?)?;
        if data["version"] != 1 || !data["families"].is_object() {
            return Err(
                format!("invalid public/{fonts}, expected a version 1 font manifest").into(),
            );
        }
        if let Some(preloads) = data["preloads"].as_array() {
            for preload in preloads {
                let file = preload["file"]
                    .as_str()
                    .ok_or("invalid Vite font preload")?;
                if !assets.contains(&format!("build/{file}")) {
                    plan.blocked.insert(
                        format!("public/build/{file}"),
                        "missing Vite font preload".into(),
                    );
                }
            }
        }
        if let Some(file) = data["style"]["file"].as_str() {
            let name = format!("build/{file}");
            if file.ends_with(".css") && assets.contains(&name) {
                assets.copy_private(&name, "public/", root, resources)?;
            } else {
                plan.blocked.insert(
                    format!("public/{name}"),
                    "missing Vite font stylesheet".into(),
                );
            }
        }
    }
    Ok(())
}

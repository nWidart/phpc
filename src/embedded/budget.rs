// Rank only compressed VM images. Keep a linked, compressed executable
// available until a replacement is known to satisfy the whole-file limit.
use super::{Image, Storage};
use crate::Result;
use std::collections::BTreeSet;
use tempfile::TempPath;

#[derive(Debug)]
struct Candidate<'a> {
    name: &'a str,
    cost: u64,
    benefit: u64,
}

fn rank<'a>(images: &[Image<'a>], storage: &Storage) -> Vec<Candidate<'a>> {
    let mut ranked = Vec::new();
    for image in images {
        if image.resource || image.len == image.stored {
            continue;
        }
        let weight = match storage {
            Storage::Automatic(priorities) => priorities.get(image.name).copied().unwrap_or(1),
            Storage::Selected(trace) => match trace.get(image.name) {
                Some(&hits) => hits,
                None => continue,
            },
            _ => 1,
        };
        // Compression accepts at most u32::MAX bytes and traces at most
        // 100,000 records. Estimate work avoided by bytes no longer inflated.
        ranked.push(Candidate {
            name: image.name,
            cost: (image.len - image.stored) as u64,
            benefit: image.len as u64 * u64::from(weight),
        });
    }
    ranked.sort_unstable_by(|a, b| {
        // Compare benefit per extra byte exactly, including large profiles.
        let left = u128::from(a.benefit) * u128::from(b.cost);
        let right = u128::from(b.benefit) * u128::from(a.cost);
        right
            .cmp(&left)
            .then_with(|| b.benefit.cmp(&a.benefit))
            .then_with(|| a.name.cmp(b.name))
    });
    ranked
}

fn select<'a>(ranked: &[Candidate<'a>], allowance: u64) -> (BTreeSet<&'a str>, u64) {
    let mut remaining = allowance;
    let mut selected = BTreeSet::new();
    let mut benefit = 0u128;
    for item in ranked {
        if item.cost <= remaining {
            selected.insert(item.name);
            remaining -= item.cost;
            benefit += u128::from(item.benefit);
        }
    }
    // A small dense item can crowd out one much more valuable large image.
    if let Some(best) = ranked
        .iter()
        .filter(|item| item.cost <= allowance)
        .max_by_key(|item| item.benefit)
        && u128::from(best.benefit) > benefit
    {
        return (BTreeSet::from([best.name]), best.cost);
    }
    (selected, allowance - remaining)
}

#[derive(Debug)]
pub(super) struct Plan {
    pub output: TempPath,
    pub selected: usize,
    pub candidates: usize,
    pub growth: u64,
}

pub(super) fn fit<'a>(
    limit: u64,
    baseline: TempPath,
    images: &[Image<'a>],
    storage: &Storage,
    mut relink: impl FnMut(&BTreeSet<&'a str>) -> Result<TempPath>,
) -> Result<Plan> {
    let size = baseline.metadata()?.len();
    let mut allowance = limit.checked_sub(size).ok_or_else(|| {
        format!(
            "binary budget {limit} bytes is below the compressed executable size of {size} bytes"
        )
    })?;
    let ranked = rank(images, storage);
    // Section alignment and code signatures are linker-dependent. Correct
    // the estimate with observed excess, with a bounded number of links.
    for attempt in 0..3 {
        let (names, growth) = select(&ranked, allowance);
        if names.is_empty() {
            break;
        }
        let candidate = relink(&names)?;
        let actual = candidate.metadata()?.len();
        if actual <= limit {
            return Ok(Plan {
                output: candidate,
                selected: names.len(),
                candidates: ranked.len(),
                growth,
            });
        }
        allowance = growth.saturating_sub(actual - limit);
        // Several smaller payloads can link to the same padded size. On
        // the final retry leave room for alignment, bounded for small caps.
        if attempt == 1 {
            allowance -= (allowance / 8).min(16 * 1024);
        }
    }
    Ok(Plan {
        output: baseline,
        selected: 0,
        candidates: ranked.len(),
        growth: 0,
    })
}

// Reuse the compressed snapshot, including private resources and the public
// asset suffix. Do not rediscover inputs, boot PHP, or compress again on retries.
pub(super) fn repack(
    root: &std::path::Path,
    app: &crate::vm::Compiled,
    web: bool,
    layout: &[Image],
    selected: &BTreeSet<&str>,
) -> Result<()> {
    use std::io::{BufReader, Read, Write};
    let mut packed = BufReader::new(std::fs::File::open(root.join("packed.bin"))?);
    let mut writer = super::Writer::new(root, app, web)?;
    let cache = root.join(&app.system_id).join("__phpc__");
    let mut buf = Vec::new();
    for image in layout {
        buf.resize(image.stored, 0);
        packed.read_exact(&mut buf)?;
        if selected.contains(image.name) {
            let bytes = std::fs::read(cache.join(format!("{}.bin", image.name)))?;
            if crate::digest(&bytes) != app.modules[image.name] {
                return Err(format!("changed VM module {}", image.name).into());
            }
            writer.write(image, &bytes)?;
        } else {
            writer.write(image, &buf)?;
        }
    }
    writer.header.flush()?;
    if let Some(mut integrity) = writer.integrity {
        let mut size = 0;
        buf.resize(64 * 1024, 0);
        loop {
            let n = packed.read(&mut buf)?;
            if n == 0 {
                break;
            }
            writer.data.write_all(&buf[..n])?;
            integrity.update(&buf[..n]);
            size += n;
        }
        integrity.finish(root, writer.offset, size)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn module(name: &str, len: usize, stored: usize) -> Image<'_> {
        Image {
            name,
            len,
            stored,
            resource: false,
        }
    }

    fn binary(len: u64) -> TempPath {
        let file = tempfile::NamedTempFile::new().unwrap();
        file.as_file().set_len(len).unwrap();
        file.into_temp_path()
    }

    #[test]
    fn ranking_uses_hits_and_cost_then_breaks_ties_by_size_and_path() {
        let images = [
            module("z", 10, 5),
            module("y", 10, 5),
            module("x", 20, 10),
            module("dense", 8, 7),
            module("raw", 7, 7),
            Image {
                resource: true,
                ..module("data", 99, 98)
            },
        ];
        let ranked = rank(&images, &Storage::Compressed);
        assert_eq!(
            ranked.iter().map(|c| c.name).collect::<Vec<_>>(),
            ["dense", "x", "y", "z"]
        );
        assert_eq!(select(&ranked, 6), (BTreeSet::from(["dense", "y"]), 6));
        let inferred = Storage::Automatic([("z".into(), 16)].into());
        let ranked = rank(&images, &inferred);
        assert_eq!(select(&ranked, 6), (BTreeSet::from(["dense", "z"]), 6));
        let trace = Storage::Selected([("z".into(), 5), ("dense".into(), 1)].into());
        let ranked = rank(&images, &trace);
        assert_eq!(ranked.len(), 2);
        assert_eq!(select(&ranked, 5), (BTreeSet::from(["z"]), 5));
    }

    #[test]
    fn one_large_module_can_outweigh_the_greedy_selection() {
        let images = [module("dense", 8, 7), module("big", 60, 50)];
        assert_eq!(
            select(&rank(&images, &Storage::Compressed), 10),
            (BTreeSet::from(["big"]), 10)
        );
    }

    #[test]
    fn last_retry_crosses_a_linker_padding_boundary() {
        let images = [
            module("a", 160, 80),
            module("b", 32, 16),
            module("c", 6, 3),
            module("d", 2, 1),
        ];
        let mut counts = Vec::new();
        let plan = fit(200, binary(100), &images, &Storage::Compressed, |names| {
            counts.push(names.len());
            Ok(binary(if names.contains("b") { 201 } else { 185 }))
        })
        .unwrap();
        assert_eq!(counts, [4, 3, 3]);
        assert_eq!(plan.growth, 84);
        assert_eq!(plan.output.metadata().unwrap().len(), 185);
    }

    #[test]
    fn measured_linker_overhead_can_shrink_or_exhaust_the_allowance() {
        let images = [module("a", 30, 20), module("b", 20, 12)];
        let mut attempts = Vec::new();
        let plan = fit(118, binary(100), &images, &Storage::Compressed, |names| {
            attempts.push(names.clone());
            Ok(binary(if names.len() == 2 { 120 } else { 112 }))
        })
        .unwrap();
        assert_eq!(
            attempts,
            [BTreeSet::from(["a", "b"]), BTreeSet::from(["a"])]
        );
        assert_eq!((plan.selected, plan.growth), (1, 10));
        assert_eq!(plan.output.metadata().unwrap().len(), 112);
        for cap in [100, 118] {
            let plan = fit(cap, binary(100), &images, &Storage::Compressed, |_| {
                assert_ne!(cap, 100);
                Ok(binary(140))
            })
            .unwrap();
            assert_eq!(plan.selected, 0);
            assert_eq!(plan.output.metadata().unwrap().len(), 100);
        }
        assert!(
            fit(
                99,
                binary(100),
                &images,
                &Storage::Compressed,
                |_| unreachable!()
            )
            .is_err()
        );
    }
}

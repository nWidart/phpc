use crate::Result;
use sha2::{Digest, Sha256};
use std::fs;
use std::path::Path;
use std::process::Command;

// Recomputed by phpc_verify_images before readiness. Hash the stored form so
// verification doesn't require inflating every module or starting a request.
pub(super) struct Integrity(Sha256);

impl Integrity {
    pub fn new(entry: &str) -> Self {
        Self(Sha256::new().chain_update(entry).chain_update([0]))
    }

    pub fn record(&mut self, name: &str, asset: bool, length: usize, stored: &[u8]) {
        self.0.update(name);
        self.0.update([0, u8::from(asset)]);
        self.0.update(length.to_ne_bytes());
        self.0.update(stored.len().to_ne_bytes());
        self.0.update(stored);
    }

    pub fn finish(self, root: &Path, size: usize) -> Result<()> {
        let bytes = self.0.finalize();
        fs::write(
            root.join("integrity.h"),
            format!(
                "#define IMAGE_SIZE {size}\nstatic const unsigned char expected[] = {{ {} }};\n",
                bytes
                    .iter()
                    .map(u8::to_string)
                    .collect::<Vec<_>>()
                    .join(",")
            ),
        )?;
        Ok(())
    }
}

pub(super) fn link(cc: &mut Command, root: &Path, host: &Path) -> Result<()> {
    fs::write(root.join("web.h"), include_str!("web/web.h"))?;
    fs::write(root.join("web.c"), include_str!("web/web.c"))?;
    cc.args(["-DPHPC_WEB=1", "-I.", "web.c"])
        .arg(host.canonicalize()?);
    Ok(())
}

#[cfg(test)]
mod tests;

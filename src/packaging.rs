use crate::Result;
use std::path::Path;

// The host provides zlib for the packer, generated launcher and PHP extension.
// Keep incompressible data verbatim. Each VM record is independently seekable.
#[link(name = "z")]
unsafe extern "C" {
    fn compress2(dest: *mut u8, size: *mut usize, src: *const u8, len: usize, level: i32) -> i32;
}

pub fn compress(input: &[u8]) -> Result<Option<Vec<u8>>> {
    if input.len() < 256 || input.len() > u32::MAX as usize {
        return Ok(None);
    }
    let mut size = input.len() - 1;
    let mut output = vec![0; size];
    // SAFETY: disjoint buffers, size is the writable capacity, and zlib's
    // uLong is pointer-sized on the supported LP64 architectures.
    let result = unsafe {
        compress2(
            output.as_mut_ptr(),
            &mut size,
            input.as_ptr(),
            input.len(),
            6,
        )
    };
    match result {
        0 => {
            output.truncate(size);
            Ok(Some(output))
        }
        -5 => Ok(None), // Z_BUF_ERROR, no size saving
        code => Err(format!("zlib compression failed ({code})").into()),
    }
}

pub fn strict_plan(
    project: &crate::project::Project,
    root: &Path,
    policy: Option<&Path>,
) -> Result<crate::source::Plan> {
    let plan = crate::source::plan(project, &root.join("app"), policy)?;
    if !plan.blocked.is_empty() {
        let reasons = plan
            .blocked
            .iter()
            .map(|(path, why)| format!("{path}: {why}"))
            .collect::<Vec<_>>()
            .join("\n");
        return Err(format!("cannot build without source:\n{reasons}").into());
    }
    plan.install_templates(&root.join("app"))?;
    Ok(plan)
}

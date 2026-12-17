use std::fmt::Write;
use std::fs;
use std::path::Path;
use std::process::Command;

use crate::Result;
use crate::ir::{CheckedOp, Program};

fn rewrite(program: &Program) -> String {
    let mut php = String::new();
    let mut cursor = 0;
    for (i, kernel) in program.native.iter().enumerate() {
        let [lhs, rhs] = kernel.arguments();
        let fallback = &kernel.on_overflow;
        php.push_str(&program.source[cursor..fallback.start]);
        // Separate the qualified call from a tightly spelled 'return$x'.
        // ?? short-circuits the original expression on native success.
        php.push_str(&format!(
            " \\{}\\phpc_native_{i}({lhs}, {rhs}) ?? ",
            program.helper_namespace
        ));
        php.push_str(&program.source[fallback.clone()]);
        cursor = fallback.end;
    }
    php.push_str(&program.source[cursor..]);
    php
}

#[derive(PartialEq)]
pub enum Target {
    Run,
    Reusable,
    Vm,
}

pub fn emit(program: Program, out: &Path, target: Target) -> Result<()> {
    if !program.native.is_empty() || target == Target::Vm {
        build_module(&program, out, target)?;
    }
    fs::write(out.join("main.php"), rewrite(&program))?;
    Ok(())
}

fn build_module(program: &Program, out: &Path, target: Target) -> Result<()> {
    let mut kernels = String::new();
    let mut entries = String::new();
    for (i, kernel) in program.native.iter().enumerate() {
        let intrinsic = match kernel.op {
            CheckedOp::Add => "__builtin_add_overflow",
            CheckedOp::Sub => "__builtin_sub_overflow",
            CheckedOp::Mul => "__builtin_mul_overflow",
        };
        kernels.push_str(&format!("PHPC_KERNEL(phpc_native_{i}, {intrinsic})\n"));
        entries.push_str(&format!(
            "ZEND_NS_FE(\"{}\", phpc_native_{i}, phpc_args)\n",
            program.helper_namespace
        ));
    }
    let mut template = include_str!("module.c").to_owned();
    if target == Target::Vm {
        template = template
            .replace("/* vm loader */", include_str!("vm.c"))
            .replace("/* vm startup */", "vm_start();");
        entries.push_str(&format!(
            "ZEND_NS_FE(\"{}\", phpc_compile_module, module_args)\n",
            program.helper_namespace
        ));
    }
    let c = template
        .replace("/* kernels */", &kernels)
        .replace("/* entries */", &entries);
    fs::write(out.join("native.c"), c)?;
    let includes = Command::new("php-config").arg("--includes").output()?;
    if !includes.status.success() {
        return Err("php-config --includes failed".into());
    }
    let mut cc = Command::new("cc");
    cc.current_dir(out).args(["-O2", "-fPIC"]);
    if target == Target::Run {
        // Only the ephemeral extension knows about the private snapshot.
        // Encode path bytes so quotes and backslashes cannot change the C literal.
        let mut path = String::new();
        let main = out.canonicalize()?.join("main.php");
        for byte in main.as_os_str().as_encoded_bytes() {
            write!(path, "\\x{byte:02x}")?;
        }
        cc.arg(format!(r#"-DPHPC_RUN_SOURCE="{path}""#));
    }
    if cfg!(target_os = "macos") {
        cc.args(["-bundle", "-undefined", "dynamic_lookup"]);
    } else {
        cc.arg("-shared");
    }
    cc.args(std::str::from_utf8(&includes.stdout)?.split_whitespace());
    if !cc.args(["native.c", "-o", "native.so"]).status()?.success() {
        return Err("failed to compile PHP extension".into());
    }
    Ok(())
}

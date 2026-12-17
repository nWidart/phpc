mod frontend;

use frontend::{Op, Program};
use std::env;
use std::fmt::Write;
use std::fs;
use std::path::Path;
use std::process::{Command, ExitCode};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(PartialEq)]
enum Target {
    Run,
    Reusable,
}

fn emit(program: Program, out: &Path, target: Target) -> Result<()> {
    if !program.native.is_empty() {
        build_module(&program.native, out, target)?;
    }
    fs::write(out.join("main.php"), program.php)?;
    Ok(())
}

fn build_module(ops: &[Op], out: &Path, target: Target) -> Result<()> {
    let mut kernels = String::new();
    let mut entries = String::new();
    for (i, op) in ops.iter().enumerate() {
        kernels.push_str(&format!(
            "PHPC_KERNEL(phpc_native_{i}, {})\n",
            op.intrinsic()
        ));
        entries.push_str(&format!("PHP_FE(phpc_native_{i}, phpc_args)\n"));
    }
    let c = include_str!("module.c")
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

fn cli() -> Result<ExitCode> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    match args.as_slice() {
        [cmd, input, out] if cmd == "build" => {
            let program = frontend::compile(&fs::read_to_string(input)?)?;
            let hybrid = !program.native.is_empty();
            fs::create_dir(out)?;
            emit(program, out.as_ref(), Target::Reusable)?;
            println!(
                "Built {} ({})",
                Path::new(out).display(),
                if hybrid { "native + Zend" } else { "Zend only" }
            );
            Ok(ExitCode::SUCCESS)
        }
        [cmd, input, rest @ ..] if cmd == "run" => {
            let program = frontend::compile(&fs::read_to_string(input)?)?;
            let mut php = Command::new("php");
            php.arg("-n");
            let temp;
            if !program.native.is_empty() {
                temp = tempfile::tempdir()?;
                let out = temp.path();
                emit(program, out, Target::Run)?;
                php.arg("-d")
                    .arg(format!("extension={}", out.join("native.so").display()));
            }
            let status = php.arg("-f").arg(input).arg("--").args(rest).status()?;
            Ok(ExitCode::from(status.code().unwrap_or(1) as u8))
        }
        _ => Err(
            "usage: phpc build <script.php> <new-directory> | phpc run <script.php> [args...]"
                .into(),
        ),
    }
}

fn main() -> ExitCode {
    cli().unwrap_or_else(|e| {
        eprintln!("phpc: {e}");
        ExitCode::FAILURE
    })
}

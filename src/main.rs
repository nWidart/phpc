mod backend;
mod docker;
mod doctor;
#[cfg(any(target_os = "macos", target_os = "linux"))]
mod embedded;
mod extensions;
mod frontend;
mod ir;
mod laravel;
mod launch;
#[cfg(target_os = "macos")]
mod macos_runtime;
#[cfg(any(target_os = "macos", target_os = "linux"))]
mod packaging;
mod parser;
mod profile;
mod project;
mod ranges;
mod source;
#[cfg(target_os = "macos")]
mod standalone;
mod vm;

use backend::{Target, emit};
use ir::Op;
use std::env;
use std::fs;
use std::path::Path;
use std::process::{Command, ExitCode};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn php_exit(status: std::process::ExitStatus) -> ExitCode {
    #[cfg(unix)]
    {
        use std::os::unix::process::ExitStatusExt;
        if let Some(signal) = status.signal() {
            eprintln!("phpc: PHP terminated by signal {signal}");
            return ExitCode::from(128 + signal as u8);
        }
    }
    ExitCode::from(status.code().unwrap_or(1) as u8)
}

fn digest(bytes: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    format!("{:x}", Sha256::digest(bytes))
}

fn inspect(program: &ir::Program) -> Result<()> {
    let functions: Vec<_> = program
        .native
        .iter()
        .enumerate()
        .map(|(i, kernel)| {
            let (operation, operands) = if let Some((op, inputs)) = kernel.leaf() {
                let name = match op {
                    Op::Add => "checked_add",
                    Op::Sub => "checked_sub",
                    Op::Mul => "checked_mul",
                    Op::And => "bitwise_and",
                    Op::IntDiv => "checked_intdiv",
                    Op::Rem => "checked_remainder",
                };
                (name, inputs.map(|i| &kernel.params[i]).to_vec())
            } else {
                (
                    if matches!(kernel.body, ir::Body::JsonResponse { .. }) {
                        "checked_json_response"
                    } else if matches!(kernel.body, ir::Body::Json(_)) {
                        "checked_json"
                    } else if kernel
                        .integer()
                        .is_some_and(|body| body.result == ir::RegionResult::Array)
                    {
                        "checked_array"
                    } else if kernel.integer().is_some_and(|body| body.effects.reads_rows) {
                        "checked_foreach"
                    } else if kernel.has_loop() {
                        "checked_loop"
                    } else {
                        "checked_region"
                    },
                    kernel.params.iter().collect(),
                )
            };
            let mut record = serde_json::json!({
                "function": kernel.name,
                "line": kernel.line,
                "trace": format!("phpc_native_{i}"),
                "operation": operation,
                "operands": operands,
                "on_overflow": {"zend_bytes": [kernel.on_overflow.start, kernel.on_overflow.end]},
            });
            if let ir::Body::Json(plan) = &kernel.body {
                record["schema"] = serde_json::json!(plan);
            }
            if let ir::Body::JsonResponse { decoder, key } = &kernel.body {
                record["response"] = serde_json::json!({"decoder": decoder, "key": key});
            }
            record
        })
        .collect();
    println!("{}", serde_json::to_string_pretty(&functions)?);
    Ok(())
}

const VERSION: &str = concat!("phpc ", env!("CARGO_PKG_VERSION"));

const HELP: &str = "Compile selected PHP functions to native code and run the rest in Zend.

Usage: phpc <command> [options]

Getting started
  doctor                         Test native compilation and the configured SDK
  inspect <script.php>           Show which functions can compile
  run <script.php> [args...]     Compile and run a script
  compile <script.php> -o FILE   Build an executable with the phpc SDK
  compile --docker [--offline] <script.php> -o FILE
                                Build a Linux executable using Docker

Applications
  serve                          Preview an installed Composer project
  build --web -o FILE            Build a web executable with the phpc SDK
  init --docker                  Generate Docker files for a Composer project

Options
  -h, --help                     Show this help
  -V, --version                  Print the compiler version

Run phpc with no arguments for all command forms.";

fn cli() -> Result<ExitCode> {
    let mut args: Vec<_> = env::args_os().skip(1).collect();
    // Docker and informational flags also work without a usable local SDK.
    match args.as_slice() {
        #[cfg(unix)]
        [cmd, flag, rest @ ..] if cmd == "compile" && flag == "--docker" => {
            docker::compile(rest)?;
            return Ok(ExitCode::SUCCESS);
        }
        [flag] if flag == "--help" || flag == "-h" => {
            println!("{VERSION}\n{HELP}");
            return Ok(ExitCode::SUCCESS);
        }
        [flag] if flag == "--version" || flag == "-V" => {
            println!("{VERSION}");
            return Ok(ExitCode::SUCCESS);
        }
        _ => {}
    }
    #[cfg(any(target_os = "macos", target_os = "linux"))]
    embedded::activate_sdk()?;
    if matches!(args.as_slice(), [cmd] if cmd == "doctor") {
        println!("{VERSION}");
        doctor::run()?;
        return Ok(ExitCode::SUCCESS);
    }
    let extensions = extensions::Selection::parse(&mut args)?;
    match args.as_slice() {
        [cmd, flag, rest @ ..] if cmd == "init" && flag == "--docker" => {
            docker::init(rest)?;
            return Ok(ExitCode::SUCCESS);
        }
        [cmd, mode, flag, path, input, out]
            if cmd == "build" && mode == "--composer" && flag == "--profile" =>
        {
            project::build_profiled(input.as_ref(), out.as_ref(), path.as_ref())?;
            return Ok(ExitCode::SUCCESS);
        }
        [cmd, flag, path, input, _] if cmd == "build" && flag == "--profile" => {
            profile::request(path.as_ref(), false, input.as_ref(), &[])?;
            args.drain(1..3);
        }
        [cmd, mode, flag, path, input, _, modules @ ..]
            if cmd == "standalone" && mode == "--embedded" && flag == "--profile" =>
        {
            if input.to_string_lossy().starts_with('-') {
                return Err(
                    "profiled embedded builds require explicit files and default settings".into(),
                );
            }
            profile::request(path.as_ref(), true, input.as_ref(), modules)?;
            args.drain(2..4);
        }
        [cmd, flag, input, out, rest @ ..] if cmd == "profile" && flag == "--embedded" => {
            return profile::collect(profile::Mode::Embedded, input.as_ref(), out.as_ref(), rest);
        }
        [cmd, flag, input, out, rest @ ..] if cmd == "profile" && flag == "--composer" => {
            return profile::collect(profile::Mode::Composer, input.as_ref(), out.as_ref(), rest);
        }
        [cmd, input, out, rest @ ..]
            if cmd == "profile" && input != "--embedded" && input != "--composer" =>
        {
            return profile::collect(profile::Mode::Single, input.as_ref(), out.as_ref(), rest);
        }
        _ => {}
    }
    let strict = args.len() >= 3
        && args[0] == "standalone"
        && args[1] == "--composer-vm"
        && args[2] == "--no-source";
    if strict {
        args.remove(2);
    }
    let policy = if strict && args.get(2).is_some_and(|s| s == "--policy") {
        if args.len() < 6 {
            return Err("--policy requires a file, entry and output".into());
        }
        args.remove(2);
        Some(std::path::PathBuf::from(args.remove(2)))
    } else {
        None
    };
    let local = matches!(args.as_slice(), [cmd, flag, ..] if cmd == "pack" && flag == "--local");
    if local {
        args.remove(1);
    }
    let laravel = match args.as_slice() {
        [cmd, flag, option, _, _]
            if (cmd == "build" && flag == "--composer")
                || (cmd == "standalone" && (flag == "--composer" || flag == "--composer-vm")) =>
        {
            let mode = option
                .to_str()
                .and_then(laravel::Mode::parse)
                .ok_or("unknown Composer option")?;
            args.remove(2);
            mode
        }
        _ => laravel::Mode::Off,
    };
    if strict && args.len() != 4 {
        return Err("standalone --composer-vm --no-source requires an entry and output".into());
    }
    match args.as_slice() {
        #[cfg(any(target_os = "macos", target_os = "linux"))]
        [cmd, rest @ ..] if cmd == "compile" => {
            let [input, flag, output] = rest else {
                return Err("usage: phpc compile <script.php> -o <new-executable>".into());
            };
            if flag != "-o" || input.to_string_lossy().starts_with('-') {
                return Err("usage: phpc compile <script.php> -o <new-executable>".into());
            }
            embedded::build(&[input.clone(), output.clone()])?;
            Ok(ExitCode::SUCCESS)
        }
        #[cfg(any(target_os = "macos", target_os = "linux"))]
        [cmd, rest @ ..] if cmd == "serve" => {
            embedded::serve(rest)?;
            Ok(ExitCode::SUCCESS)
        }
        [cmd] if cmd == "extensions" => {
            extensions::report(None)?;
            Ok(ExitCode::SUCCESS)
        }
        [cmd, flag, dir] if cmd == "extensions" && flag == "--extension-dir" => {
            extensions::report(Some(dir.into()))?;
            Ok(ExitCode::SUCCESS)
        }
        #[cfg(any(target_os = "macos", target_os = "linux"))]
        [cmd, flag, rest @ ..] if cmd == "audit" && flag == "--laravel" => {
            embedded::audit_laravel(rest)?;
            Ok(ExitCode::SUCCESS)
        }
        [cmd, input] if cmd == "audit" => {
            source::audit(input.as_ref(), None)?;
            Ok(ExitCode::SUCCESS)
        }
        [cmd, flag, policy, input] if cmd == "audit" && flag == "--policy" => {
            source::audit(input.as_ref(), Some(policy.as_ref()))?;
            Ok(ExitCode::SUCCESS)
        }
        [cmd, flag, input] if cmd == "discover" && flag == "--reachability" => {
            let report = project::reachability(input.as_ref(), &extensions)?;
            println!("{}", serde_json::to_string_pretty(&report)?);
            Ok(ExitCode::SUCCESS)
        }
        [cmd, input] if cmd == "discover" => {
            println!(
                "{}",
                serde_json::to_string_pretty(&project::discover_with(input.as_ref(), &extensions, &Default::default())?)?
            );
            Ok(ExitCode::SUCCESS)
        }
        [cmd, flag, rest @ ..] if cmd == "build" && flag == "--web" => {
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            {
                embedded::build_web(rest)?;
                Ok(ExitCode::SUCCESS)
            }
            #[cfg(not(any(target_os = "macos", target_os = "linux")))]
            {
                let _ = rest;
                Err("web builds require macOS arm64 or 64-bit Linux".into())
            }
        }
        [cmd, flag, input, out] if cmd == "build" && flag == "--composer" => {
            project::build(input.as_ref(), out.as_ref(), laravel)?;
            Ok(ExitCode::SUCCESS)
        }
        [cmd, flag, input, out] if cmd == "standalone" && (flag == "--composer" || flag == "--composer-vm") => {
            #[cfg(target_os = "macos")]
            {
                standalone::composer(input.as_ref(), out.as_ref(), flag == "--composer-vm", laravel, &extensions, strict, policy.as_deref())?;
                println!("Built standalone executable {}", Path::new(out).display());
                Ok(ExitCode::SUCCESS)
            }
            #[cfg(not(target_os = "macos"))]
            {
                let _ = (input, out, policy);
                Err("standalone currently requires a macOS build host".into())
            }
        }
        [cmd, flag, rest @ ..] if cmd == "standalone" && flag == "--embedded" => {
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            {
                if !extensions.required.is_empty() {
                    return Err("use --embedded --auto-extensions with --extension for linked modules".into());
                }
                embedded::build(rest)?;
                Ok(ExitCode::SUCCESS)
            }
            #[cfg(not(any(target_os = "macos", target_os = "linux")))]
            {
                let _ = rest;
                Err("embedded standalone requires macOS arm64 or 64-bit Linux".into())
            }
        }
        [cmd, input, out, modules @ ..] if cmd == "standalone" => {
            #[cfg(target_os = "macos")]
            {
                standalone::build(input.as_ref(), out.as_ref(), modules, &extensions)?;
                println!("Built standalone executable {}", Path::new(out).display());
                Ok(ExitCode::SUCCESS)
            }
            #[cfg(not(target_os = "macos"))]
            {
                let _ = (input, out, modules);
                Err("standalone currently requires a macOS build host".into())
            }
        }
        [cmd, flag, input, out, modules @ ..] if cmd == "pack" && flag == "--files" && !local => {
            vm::pack_files(input.as_ref(), out.as_ref(), modules, &extensions)?;
            println!("Packed {}", Path::new(out).display());
            Ok(ExitCode::SUCCESS)
        }
        [cmd, input, out, modules @ ..] if cmd == "pack" => {
            vm::pack(input.as_ref(), out.as_ref(), modules, local, &extensions)?;
            println!("Packed {}", Path::new(out).display());
            Ok(ExitCode::SUCCESS)
        }
        [cmd, out, rest @ ..] if cmd == "exec" => vm::execute(out.as_ref(), rest),
        [cmd, input] if cmd == "inspect" => {
            inspect(&frontend::compile(read_source(input.as_ref())?)?)?;
            Ok(ExitCode::SUCCESS)
        }
        [cmd, input, out] if cmd == "build" => {
            let program = frontend::compile(read_source(input.as_ref())?)?;
            let hybrid = !program.native.is_empty();
            create_output(out.as_ref())?;
            emit(program, out.as_ref(), Target::Reusable)?;
            println!(
                "Built {} ({})",
                Path::new(out).display(),
                if hybrid { "native + Zend" } else { "Zend only" }
            );
            Ok(ExitCode::SUCCESS)
        }
        [cmd, input, rest @ ..] if cmd == "run" => {
            // Do not decode arbitrary PHP strings or binary halt payloads.
            let bytes = fs::read(input)
                .map_err(|e| format!("cannot read {}: {e}", Path::new(input).display()))?;
            let program = match String::from_utf8(bytes) {
                Ok(source) => frontend::compile_for_run(source)?,
                Err(_) => None,
            };
            let mut php = Command::new("php");
            php.arg("-n");
            extensions.configure(&mut php);
            let temp;
            if let Some(program) = program.filter(|p| !p.native.is_empty()) {
                temp = tempfile::tempdir()?;
                let out = temp.path();
                emit(program, out, Target::Run)?;
                php.arg("-d")
                    .arg(format!("extension={}", out.join("native.so").display()));
            }
            let status = php.arg("-f").arg(input).arg("--").args(rest).status()?;
            Ok(php_exit(status))
        }
        _ => Err("usage: phpc --help | --version | doctor\n\
             phpc compile <script.php> -o <new-executable>\n\
             phpc compile --docker [--offline] <script.php> -o <new-executable>\n\
             phpc extensions [--extension-dir DIR]\n\
             phpc run|discover|pack|standalone [--extensions name[,name...] [--extension-dir DIR]] ...\n\
             phpc profile [--embedded] <script.php> <new-profile.json> [relative-module.php ...] [-- args...]\n\
             phpc profile --composer <entry> <new-profile.json> [-- args...]\n\
             phpc build --composer --profile <profile.json> <entry> <new-directory>\n\
             phpc init --docker [--trust-laravel] [--images FILE | --local]\n\
             phpc serve [--entry FILE] [--public-root DIR] [--trust-laravel] [--policy FILE] [-d name=value ...] [--port PORT] [--workers N]\n\
             phpc build --web [--binary-budget=BYTES] [--raw-modules[=TRACE]] [--auto-extensions [--extension NAME ...]] [-d name=value ...] [--public-root DIR] [--composer|--trust-laravel [--policy FILE]] [entry.php [relative-module.php ...]] -o <new-executable>\n\
             phpc build --profile <profile.json> <script.php> <new-directory>\n\
             phpc standalone --embedded --profile <profile.json> <script.php> <new-executable> [relative-module.php ...]\n\
             phpc inspect <script.php>\n\
             phpc run <script.php> [args...]\n\
             phpc discover [--reachability] <entry>\n\
             phpc audit [--laravel] [--policy FILE] <entry>\n\
             phpc build [--composer [--laravel-di|--laravel-http[=actions,session,cookies,history,transients,pipeline,routes,wire,guards,factories,injected,gather,cors,dispatch]]] <script.php> <new-directory>\n\
             phpc pack [--local|--files] <script.php> <new-directory> [relative-module.php ...] [--asset file ...]\n\
             phpc exec <directory> [args...]\n\
             phpc standalone --embedded [--binary-budget=BYTES] [--raw-modules[=TRACE]] [--auto-extensions [--extension NAME ...]] [-d name=value ...] [--composer [--policy FILE]] <script.php> <new-executable> [relative-module.php ...]\n\
             phpc standalone [--composer|--composer-vm [--no-source [--policy FILE]]] [--laravel-di|--laravel-http[=actions,session,cookies,history,transients,pipeline,routes,wire,guards,factories,injected,gather,cors,dispatch]] <script.php> <new-executable> [relative-module.php ...]"
            .into()),
    }
}

fn main() -> ExitCode {
    cli().unwrap_or_else(|e| {
        if let Some(vm::CompileError(output)) = e.downcast_ref() {
            use std::io::{self, Write};
            let _ = io::stdout().write_all(&output.stdout);
            let _ = io::stderr().write_all(&output.stderr);
            return php_exit(output.status);
        }
        eprintln!("phpc: {e}");
        if e.downcast_ref::<std::io::Error>()
            .is_some_and(|e| e.kind() == std::io::ErrorKind::NotFound)
            && !php_on_path()
        {
            eprintln!("phpc: php is not on PATH. Install a PHP 8.3 or 8.4 NTS CLI.");
        }
        ExitCode::FAILURE
    })
}

/// Most commands start `php` by name, so a missing CLI surfaces as a bare
/// NotFound error. Name the likely cause instead.
fn php_on_path() -> bool {
    env::var_os("PATH")
        .is_some_and(|path| env::split_paths(&path).any(|dir| dir.join("php").is_file()))
}

/// Reads a PHP source file, naming it when that fails.
fn read_source(path: &Path) -> Result<String> {
    fs::read_to_string(path).map_err(|e| format!("cannot read {}: {e}", path.display()).into())
}

/// Creates a new output directory, naming it when that fails.
fn create_output(out: &Path) -> Result<()> {
    fs::create_dir(out).map_err(|e| format!("cannot create {}: {e}", out.display()).into())
}

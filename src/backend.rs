use std::collections::BTreeMap;
use std::fmt::Write;
use std::fs;
use std::path::Path;
use std::process::Command;

use crate::Result;
use crate::ir::{Comparison, Kernel, Op, Program, RowKind, Step, Value};

fn rewrite(program: &Program) -> String {
    let mut php = String::new();
    let mut cursor = 0;
    let mut scratch = "$__phpc_result".to_owned();
    while program.source.contains(&scratch) {
        scratch.push('_');
    }
    for (i, kernel) in program.native.iter().enumerate() {
        let fallback = &kernel.on_overflow;
        php.push_str(&program.source[cursor..fallback.start]);
        let call = format!(
            "\\{}\\phpc_native_{i}({})",
            program.helper_namespace,
            kernel.params.join(", ")
        );
        if kernel.leaf().is_some() {
            // Separate the qualified call from a tightly spelled 'return$x'.
            php.push_str(&format!(" {call} ?? "));
        } else {
            // No newlines. On NULL, Zend starts with the original parameters
            // and none of the private, potentially partial native state.
            php.push_str(&format!(
                "if (({scratch} = {call}) !== null) return {scratch}; "
            ));
        }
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
    let mut fields = BTreeMap::new();
    let mut kernels = String::new();
    let mut entries = String::new();
    for (i, kernel) in program.native.iter().enumerate() {
        emit_kernel(&mut kernels, i, kernel, &mut fields)?;
        writeln!(
            entries,
            "ZEND_NS_FE(\"{}\", phpc_native_{i}, phpc_args_{i})",
            program.helper_namespace
        )?;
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
    let mut names = String::new();
    let mut fields: Vec<_> = fields.into_iter().collect();
    fields.sort_by_key(|(_, index)| *index);
    for (name, _) in fields {
        names.push_str("    \"");
        for byte in name.bytes() {
            write!(names, "\\x{byte:02x}")?;
        }
        writeln!(names, "\",")?;
    }
    let c = template
        .replace("/* field names */", &names)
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

// C identifiers are entirely compiler-generated. Never interpolate PHP text.
fn value(v: Value) -> String {
    match v {
        Value::Literal(n) => format!("((zend_long){n})"),
        Value::Slot(i) => format!("v{i}"),
    }
}

fn emit_steps(
    c: &mut String,
    steps: &[Step],
    indent: &str,
    fields: &mut BTreeMap<String, usize>,
) -> std::fmt::Result {
    for step in steps {
        match *step {
            Step::Set { dest, value: src } => writeln!(c, "{indent}v{dest} = {};", value(src))?,
            Step::Binary { dest, op, args } => {
                let [a, b] = args.map(value);
                let builtin = match op {
                    Op::Add => "__builtin_add_overflow",
                    Op::Sub => "__builtin_sub_overflow",
                    Op::Mul => "__builtin_mul_overflow",
                    Op::IntDiv => {
                        writeln!(
                            c,
                            "{indent}if (!phpc_divide({a}, {b}, &v{dest})) goto fallback;"
                        )?;
                        continue;
                    }
                    Op::And => {
                        writeln!(c, "{indent}v{dest} = {a} & {b};")?;
                        continue;
                    }
                };
                writeln!(
                    c,
                    "{indent}if ({builtin}({a}, {b}, &v{dest})) goto fallback;"
                )?;
            }
            Step::Branch {
                comparison,
                args,
                ref yes,
                ref no,
            } => {
                let [a, b] = args.map(value);
                let cmp = match comparison {
                    Comparison::Less => "<",
                    Comparison::LessEqual => "<=",
                    Comparison::Greater => ">",
                    Comparison::GreaterEqual => ">=",
                    Comparison::Equal => "==",
                    Comparison::NotEqual => "!=",
                };
                let inner = format!("{indent}    ");
                writeln!(c, "{indent}if ({a} {cmp} {b}) {{")?;
                emit_steps(c, yes, &inner, fields)?;
                if !no.is_empty() {
                    writeln!(c, "{indent}}} else {{")?;
                    emit_steps(c, no, &inner, fields)?;
                }
                writeln!(c, "{indent}}}")?;
            }
            Step::Each {
                array,
                kind,
                ref body,
            } => {
                // Raw, read-only zvals. Never dereference references, invoke
                // handlers, or convert data before deciding to replay.
                writeln!(c, "{indent}zval *row;\n{indent}uint32_t visited = 0;")?;
                writeln!(c, "{indent}ZEND_HASH_FOREACH_VAL(v{array}, row) {{")?;
                let table = match kind {
                    RowKind::Array => "Z_TYPE_P(row) == IS_ARRAY ? Z_ARRVAL_P(row) : NULL",
                    RowKind::StdClass => "phpc_properties(row)",
                };
                writeln!(c, "{indent}    const HashTable *fields = {table};")?;
                writeln!(c, "{indent}    if (!fields) goto fallback;")?;
                writeln!(
                    c,
                    "{indent}    if ((visited++ & 1023) == 0 && zend_atomic_bool_load_ex(&EG(vm_interrupt))) goto fallback;"
                )?;
                emit_steps(c, body, &format!("{indent}    "), fields)?;
                writeln!(c, "{indent}}} ZEND_HASH_FOREACH_END();")?;
            }
            Step::Field { dest, ref key } => {
                let next = fields.len();
                let id = fields.entry(key.clone()).or_insert(next);
                writeln!(
                    c,
                    "{indent}zval *field{dest} = zend_hash_find_known_hash(fields, phpc_keys[{id}]);"
                )?;
                writeln!(
                    c,
                    "{indent}if (!field{dest} || Z_TYPE_P(field{dest}) != IS_LONG) goto fallback;"
                )?;
                writeln!(c, "{indent}v{dest} = Z_LVAL_P(field{dest});")?;
            }
            Step::Loop {
                index,
                start,
                limit,
                inclusive,
                ref body,
            } => {
                // A strict upper bound always leaves room for ++index.
                // With <= MAX, let PHP handle the transition to float.
                let cmp = if inclusive {
                    writeln!(c, "{indent}if (v{limit} == ZEND_LONG_MAX) goto fallback;")?;
                    "<="
                } else {
                    "<"
                };
                writeln!(
                    c,
                    "{indent}for (v{index} = {start}; v{index} {cmp} v{limit}; ++v{index}) {{"
                )?;
                // Never invoke a PHP callback with partial native state.
                writeln!(
                    c,
                    "{indent}    if ((v{index} & 1023) == 0 && zend_atomic_bool_load_ex(&EG(vm_interrupt))) goto fallback;"
                )?;
                emit_steps(c, body, &format!("{indent}    "), fields)?;
                writeln!(c, "{indent}}}")?;
            }
        }
    }
    Ok(())
}

fn emit_kernel(
    c: &mut String,
    i: usize,
    kernel: &Kernel,
    fields: &mut BTreeMap<String, usize>,
) -> std::fmt::Result {
    let n = kernel.params.len();
    writeln!(
        c,
        "ZEND_BEGIN_ARG_WITH_RETURN_TYPE_INFO_EX(phpc_args_{i}, 0, {n}, IS_LONG, 1)"
    )?;
    for p in 0..n {
        let kind = if kernel.array_param == Some(p) {
            "IS_ARRAY"
        } else {
            "IS_LONG"
        };
        writeln!(c, "    ZEND_ARG_TYPE_INFO(0, arg{p}, {kind}, 0)")?;
    }
    writeln!(c, "ZEND_END_ARG_INFO()\nPHP_FUNCTION(phpc_native_{i}) {{")?;
    for slot in 0..kernel.slots {
        let ty = if kernel.array_param == Some(slot) {
            "HashTable *"
        } else {
            "zend_long "
        };
        writeln!(c, "    {ty}v{slot};")?;
    }
    writeln!(c, "    ZEND_PARSE_PARAMETERS_START({n}, {n})")?;
    for p in 0..n {
        let parse = if kernel.array_param == Some(p) {
            "Z_PARAM_ARRAY_HT"
        } else {
            "Z_PARAM_LONG"
        };
        writeln!(c, "        {parse}(v{p})")?;
    }
    writeln!(c, "    ZEND_PARSE_PARAMETERS_END();")?;
    emit_steps(c, &kernel.steps, "    ", fields)?;
    writeln!(
        c,
        "    if (trace_enabled) fprintf(stderr, \"phpc_native_{i} native\\n\");"
    )?;
    writeln!(c, "    RETURN_LONG({});", value(kernel.result))?;
    writeln!(
        c,
        "fallback:\n    if (trace_enabled) fprintf(stderr, \"phpc_native_{i} fallback\\n\");"
    )?;
    writeln!(c, "    RETURN_NULL();\n}}")
}

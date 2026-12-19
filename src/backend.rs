use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fmt::Write;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

use crate::Result;
use crate::ir::{
    ArrayKey, Body, Comparison, ConstantName, IntegerBody, JsonField, JsonPlan, Kernel, Op,
    Program, RegionResult, RowKind, Step, Value,
};
use crate::ir::{StringOp, Text};
use crate::laravel::Mode;
use crate::ranges::{self, Proofs};

pub fn rewrite(program: &Program, offset: usize) -> String {
    let mut php = String::new();
    let mut cursor = 0;
    let mut scratch = "$__phpc_result".to_owned();
    while program.source.contains(&scratch) {
        scratch.push('_');
    }
    for (i, kernel) in program.native.iter().enumerate() {
        let i = offset + i;
        let fallback = &kernel.on_overflow;
        php.push_str(&program.source[cursor..fallback.start]);
        let arrow = kernel.integer().and_then(|b| b.closure).filter(|c| c.arrow);
        let formal = kernel.params.len() - arrow.map_or(0, |c| c.captures);
        let mut call = format!("\\{}\\phpc_native_{i}(", program.helper_namespace);
        for (p, arg) in kernel.params.iter().enumerate() {
            if p != 0 {
                call.push_str(", ");
            }
            call.push_str(arg);
            if p >= formal {
                // Undefined implicit captures warn only at the original PHP read.
                call.push_str(r" ?? \null");
            }
        }
        call.push(')');
        if let Some(index) = kernel.integer().and_then(|b| b.reduction_index.as_ref()) {
            // Neither live variable is written on a miss. With the verified
            // zero start, strict bound and unit step the final index is
            // max(0, limit), including when the loop makes no trips.
            let (limit, sum) = (&kernel.params[0], &kernel.params[1]);
            let original = &program.source[fallback.clone()];
            php.push_str(&format!(
                "if (({scratch} = {call}) !== \\null) {{ {sum} = {scratch}; {index} = {limit} > 0 ? {limit} : 0; }} else {{ {original} }}"
            ));
            cursor = fallback.end;
            continue;
        }
        if arrow.is_some() {
            let original = &program.source[fallback.clone()];
            php.push_str(&format!("({call} ?? ({original}))"));
            cursor = fallback.end;
            continue;
        }
        if kernel.leaf().is_some() {
            // Separate the qualified call from a tightly spelled 'return$x'.
            // Zend compiles the left side of '??' as an isset-style read,
            // which never uses a frameless handler. '?:' reads it normally.
            // A zero result also replays the original expression: the helper
            // has no PHP-visible effects and the operation is pure, so PHP
            // still evaluates it at most once and returns the same zero.
            let original = &program.source[fallback.clone()];
            php.push_str(&format!(" {call} ?: ({original})"));
            cursor = fallback.end;
            continue;
        }
        // No newlines. On NULL, Zend starts with the original parameters
        // and none of the private, potentially partial native state.
        // A class-table guard costs more than one trip. Test the original
        // integer bound before crossing into C, without computing n + 1.
        let mut gate = String::new();
        if let Some(body) = kernel.integer()
            && body.effects.inlined_static_calls != 0
        {
            for step in &body.steps {
                if let Step::Loop {
                    start,
                    limit,
                    inclusive,
                    ..
                } = step
                {
                    let minimum = start + 2 - i64::from(*inclusive);
                    gate = format!("{} >= {minimum} && ", kernel.params[*limit]);
                }
            }
        }
        php.push_str(&format!(
            "if ({gate}({scratch} = {call}) !== \\null) return {scratch}; "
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
        build_module(&program, out, target, Mode::Off)?;
    }
    fs::write(out.join("main.php"), rewrite(&program, 0))?;
    Ok(())
}

// Keep source offsets file-local while assigning one stable helper namespace
// and contiguous IDs to every wrapper in the linked application.
pub fn link_units(
    units: Vec<(&str, PathBuf, crate::frontend::Unit)>,
    report: bool,
) -> Result<Program> {
    let mut digest = Sha256::new();
    digest.update(b"phpc-linked-v2");
    for (name, _, unit) in &units {
        digest.update(name.as_bytes());
        digest.update([0]);
        digest.update(Sha256::digest(unit.source.as_bytes()));
    }
    let candidates = crate::frontend::linked(units.iter().map(|(_, _, unit)| unit), true);
    let mut namespace = format!("Phpc_{:x}", digest.finalize());
    let selected = crate::frontend::select(
        units.iter().map(|(name, _, unit)| (*name, unit)),
        candidates,
        &mut namespace,
    )?;
    let mut merged = Program {
        source: String::new(),
        has_payload: false,
        helper_namespace: namespace,
        native: Vec::new(),
    };
    for ((file, dest, unit), native) in units.into_iter().zip(selected) {
        let offset = merged.native.len();
        let program = Program {
            native,
            has_payload: unit.has_payload(),
            source: unit.source,
            helper_namespace: merged.helper_namespace.clone(),
        };
        fs::write(dest, rewrite(&program, offset))?;
        for mut kernel in program.native {
            match &mut kernel.body {
                Body::Json(plan) => plan.consumer += offset,
                Body::JsonResponse { decoder, .. } => *decoder += offset,
                Body::Integer(_) => {}
            }
            if report {
                println!(
                    "phpc_native_{} {} ({}:{})",
                    merged.native.len(),
                    kernel.name,
                    file,
                    kernel.line
                );
            }
            merged.native.push(kernel);
        }
    }
    Ok(merged)
}

pub fn build_module(program: &Program, out: &Path, target: Target, laravel: Mode) -> Result<()> {
    let mut fields = BTreeMap::new();
    let mut kernels = String::new();
    let mut entries = String::new();
    let mut function_guard = false;
    let mut static_guard = false;
    let mut responses: BTreeMap<usize, Vec<&str>> = BTreeMap::new();
    for kernel in &program.native {
        if let Body::JsonResponse { decoder, .. } = kernel.body {
            responses.entry(decoder).or_default().push(&kernel.name);
        }
    }
    // A second definition can become eligible only during linking. Never
    // validate an inline expansion against a different same-named wrapper.
    let mut ids = BTreeMap::new();
    for (id, kernel) in program.native.iter().enumerate() {
        ids.entry(kernel.name.to_ascii_lowercase())
            .and_modify(|slot| *slot = None)
            .or_insert(Some(id));
    }
    for (i, kernel) in program.native.iter().enumerate() {
        match &kernel.body {
            Body::Integer(body) => {
                let mut guards = String::new();
                for name in &body.effects.bindings {
                    let Some(id) = ids.get(name).ok_or("lost linked PHP function")? else {
                        guards.push_str("    goto fallback;\n");
                        break;
                    };
                    let namespace = program.helper_namespace.to_ascii_lowercase();
                    if let Some((class, method)) = name.split_once("::") {
                        static_guard = true;
                        let class = key_id(&mut fields, class);
                        let method = key_id(&mut fields, method);
                        writeln!(
                            guards,
                            r#"    if (!phpc_static_bound(phpc_keys[{class}], phpc_keys[{method}], ZEND_STRL("{namespace}\\phpc_native_{id}"))) goto fallback;"#
                        )?;
                        continue;
                    }
                    function_guard = true;
                    let key = key_id(&mut fields, name);
                    writeln!(
                        guards,
                        r#"    if (!phpc_bound(phpc_keys[{key}], ZEND_STRL("{namespace}\\phpc_native_{id}"))) goto fallback;"#
                    )?;
                }
                emit_kernel(&mut kernels, i, kernel, body, &guards, &mut fields)?;
            }
            Body::Json(plan) => {
                let consumer = program.native[plan.consumer]
                    .integer()
                    .expect("verified JSON consumer");
                emit_json(&mut kernels, i, &kernel.name, plan, consumer, &mut fields)?;
                emit_json_entry(
                    &mut kernels,
                    i,
                    i,
                    None,
                    responses.get(&i).map_or(&[], Vec::as_slice),
                )?;
            }
            Body::JsonResponse { decoder, key } => {
                emit_json_entry(&mut kernels, i, *decoder, Some(key), &[])?;
            }
        }
        let entry = format!(
            "ZEND_NS_FE(\"{}\", phpc_native_{i}, phpc_args_{i})",
            program.helper_namespace
        );
        if kernel.integer().is_some() && kernel.params.len() <= FRAMELESS_ARGS {
            writeln!(
                entries,
                "#ifdef PHPC_FRAMELESS_{i}\n    ZEND_RAW_FENTRY(ZEND_NS_NAME(\"{}\", \"phpc_native_{i}\"), zif_phpc_native_{i}, phpc_args_{i}, 0, phpc_frameless_{i}, NULL)\n#else\n    {entry}\n#endif",
                program.helper_namespace
            )?;
        } else {
            writeln!(entries, "{entry}")?;
        }
    }
    // Only emitted guards need the shared wrapper check. An ambiguous
    // binding can end guard emission early with an unconditional fallback.
    let mut bindings = String::new();
    if function_guard || static_guard {
        bindings.push_str(include_str!("backend/wrapper.c"));
    }
    if function_guard {
        bindings.push_str(include_str!("backend/bound.c"));
    }
    if static_guard {
        bindings.push_str(include_str!("backend/static_bound.c"));
    }
    let mut template = include_str!("module.c")
        .replace("@PHPC_VERSION@", env!("CARGO_PKG_VERSION"))
        .replace("/* binding guards */", &bindings);
    if matches!(laravel, Mode::Http { wire: true, .. }) {
        kernels.push_str(include_str!("laravel/wire.c"));
        for name in [
            "phpc_server_headers",
            "phpc_header_map",
            "phpc_header_lines",
        ] {
            writeln!(
                entries,
                "ZEND_NS_FE(\"{}\", {name}, phpc_header_args)",
                program.helper_namespace
            )?;
        }
        template = template.replace("/* wire startup */", "phpc_wire_startup();");
    }
    if matches!(laravel, Mode::Http { cookies: true, .. }) {
        kernels.push_str(include_str!("laravel/envelope.c"));
        for name in ["phpc_unpack", "phpc_pack"] {
            writeln!(
                entries,
                "ZEND_NS_FE(\"{}\", {name}, {name}_args)",
                program.helper_namespace
            )?;
        }
        template = template.replace("/* envelope startup */", "phpc_envelope_startup();");
    }
    if let Mode::Http {
        transients,
        factories,
        gather,
        ..
    } = laravel
    {
        if transients || factories {
            kernels.push_str(include_str!("laravel/callbacks.c"));
        }
        if factories {
            kernels.push_str(include_str!("laravel/factories.c"));
            writeln!(
                entries,
                "ZEND_NS_FE(\"{}\", phpc_plain_factory, phpc_plain_factory_args)",
                program.helper_namespace
            )?;
        }
        if transients {
            kernels.push_str(include_str!("laravel/transients.c"));
            writeln!(
                entries,
                "ZEND_NS_FE(\"{}\", phpc_unobserved, phpc_unobserved_args)",
                program.helper_namespace
            )?;
        }
        if gather {
            kernels.push_str("\n#define PHPC_GATHER 1\n");
        }
        kernels.push_str(include_str!("laravel/middleware.c"));
        writeln!(
            entries,
            "ZEND_NS_FE(\"{}\", phpc_middleware, phpc_middleware_args)",
            program.helper_namespace
        )?;
        if matches!(laravel, Mode::Http { pipeline: true, .. }) {
            kernels.push_str(&include_str!("laravel/pipeline.c").replace(
                "PHPC_PIPELINE_DEPTH",
                &crate::laravel::PIPELINE_DEPTH.to_string(),
            ));
            writeln!(
                entries,
                "ZEND_NS_FE(\"{}\", phpc_pipeline, phpc_pipeline_args)",
                program.helper_namespace
            )?;
        }
        template = template.replace("/* http startup */", "const char *trace = getenv(\"PHPC_HTTP_TRACE\"); phpc_http_trace = trace && strcmp(trace, \"1\") == 0;");
    }
    if program
        .native
        .iter()
        .any(|k| matches!(k.body, Body::Json(_)))
    {
        template = template
            .replace("/* json reader */", include_str!("json.c"))
            .replace("/* json startup */", "phpc_json_startup();");
    }
    if target == Target::Vm {
        template = template
            .replace("/* vm loader */", include_str!("vm.c"))
            .replace("/* composer loader */", include_str!("project_vm.c"))
            .replace("/* virtual paths */", include_str!("vfs.c"))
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
    let probe_load = target != Target::Vm;
    compile_extension(out, target)?;
    // A module API mismatch is a startup warning. PHP can still execute the
    // unmodified script and exit successfully. Probe before running user code.
    if probe_load {
        let probe = Command::new("php")
            .args(["-n", "-d", "display_errors=stderr", "-d"])
            .arg(format!(
                "extension={}",
                out.canonicalize()?.join("native.so").display()
            ))
            .args(["-r", "exit(extension_loaded('phpc') ? 0 : 1);"])
            .output()?;
        if !probe.status.success() {
            return Err(format!("PHP could not load native.so. Check that PHP and php-config match or use the phpc SDK. {}",
                String::from_utf8_lossy(&probe.stderr).trim()).into());
        }
    }
    Ok(())
}

pub fn includes() -> Result<Vec<String>> {
    let includes = Command::new("php-config").arg("--includes").output()
        .map_err(|e| format!("cannot run php-config: {e}. Use the phpc SDK or install matching PHP development headers"))?;
    if !includes.status.success() {
        return Err("php-config --includes failed".into());
    }
    Ok(String::from_utf8(includes.stdout)?
        .split_whitespace()
        .map(str::to_owned)
        .collect())
}

pub fn run_cc(cc: &mut Command) -> Result<bool> {
    Ok(cc
        .status()
        .map_err(|e| {
            format!(
                "cannot run C compiler cc: {e}. Install a C toolchain or use the Docker builder"
            )
        })?
        .success())
}

pub fn compile_extension(out: &Path, target: Target) -> Result<()> {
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
        if target == Target::Vm {
            cc.arg("-lz");
        }
    } else {
        cc.arg("-shared");
    }
    cc.args(includes()?);
    if !run_cc(cc.args(["native.c", "-o", "native.so"]))? {
        return Err("failed to compile PHP extension".into());
    }
    Ok(())
}

// C identifiers are entirely compiler-generated. Never interpolate PHP text.
fn value(v: Value) -> String {
    match v {
        Value::Literal(n) => format!("((zend_long){n})"),
        Value::Slot(i) => format!("v{i}"),
        Value::NonInt(i) => format!("nonint{i}"),
    }
}

fn key_id(keys: &mut BTreeMap<String, usize>, name: &str) -> usize {
    let next = keys.len();
    *keys.entry(name.to_owned()).or_insert(next)
}

fn emit_region(
    c: &mut String,
    id: usize,
    name: &str,
    body: &IntegerBody,
    json: Option<&JsonPlan>,
    fields: &mut BTreeMap<String, usize>,
) -> std::fmt::Result {
    for (bare, function) in [
        (body.effects.bare_constant, "constant"),
        (body.effects.bare_ord, "ord"),
    ] {
        if bare && let Some((namespace, _)) = name.rsplit_once('\\') {
            let id = key_id(
                fields,
                &format!("{namespace}\\{function}").to_ascii_lowercase(),
            );
            writeln!(
                c,
                "    if (zend_hash_exists(EG(function_table), phpc_keys[{id}])) goto fallback;"
            )?;
        }
    }
    if body.effects.late_static {
        writeln!(
            c,
            "    zend_class_entry *called = zend_get_called_scope(caller);"
        )?;
        writeln!(
            c,
            "    if (!called || (called->ce_flags & ZEND_ACC_ANON_CLASS) || !(called->ce_flags & ZEND_ACC_CONSTANTS_UPDATED)) goto fallback;"
        )?;
    }
    if body.effects.reads_properties || body.effects.inlined_methods != 0 {
        let class = name.split_once("::").expect("property in method").0;
        let id = key_id(fields, class);
        let child = body.effects.reads_tables && body.effects.inlined_methods == 0;
        writeln!(
            c,
            "    zend_object *receiver = phpc_receiver(caller, phpc_keys[{id}], {child});"
        )?;
        writeln!(c, "    if (!receiver) goto fallback;")?;
        writeln!(
            c,
            "    zend_class_entry *scope = caller->func->common.scope;"
        )?;
    }
    if body.effects.reads_properties {
        // A Property instruction owns a fresh, immutable destination. Reuse
        // it across loop iterations only after this path has actually run.
        // A replay, interrupt or return discards every local immediately.
        writeln!(c, "    bool loaded[{}] = {{false}};", body.slots)?;
    }
    let proofs = ranges::prove(body, json);
    if !proofs.is_empty() {
        // Interval proofs assume the full signed 64-bit zend_long domain.
        writeln!(c, "    if (sizeof(zend_long) != 8) goto fallback;")?;
    }
    let checked = emit_steps(c, &body.steps, "    ", json, &proofs, fields)?;
    if std::env::var_os("PHPC_ANALYSIS").as_deref() == Some("1".as_ref()) {
        eprintln!(
            "{}",
            serde_json::json!({
                "kernel": id, "function": name, "effects": body.effects, "proven": proofs,
                "json_schema": json.is_some(), "checked": checked
            })
        );
    }
    Ok(())
}

fn text_operand(arg: &Text, keys: &mut BTreeMap<String, usize>) -> String {
    match arg {
        Text::Param(i) => format!("v{i}"),
        Text::Literal(bytes) => format!("phpc_keys[{}]", key_id(keys, bytes)),
    }
}

fn emit_steps(
    c: &mut String,
    steps: &[Step],
    indent: &str,
    json: Option<&JsonPlan>,
    proofs: &Proofs,
    fields: &mut BTreeMap<String, usize>,
) -> std::result::Result<usize, std::fmt::Error> {
    let mut checked = 0;
    for step in steps {
        match *step {
            Step::Continue => writeln!(c, "{indent}continue;")?,
            Step::NextTable { dest } => {
                writeln!(c, "{indent}ZVAL_COPY_VALUE(&scratch, &output);")?;
                writeln!(c, "{indent}v{dest} = Z_ARRVAL(scratch);")?;
                writeln!(c, "{indent}array_init(&output);")?;
            }
            Step::FirstByte { dest } => {
                writeln!(c, "{indent}if (!Z_STRLEN_P(row)) goto fallback;")?;
                writeln!(c, "{indent}v{dest} = (unsigned char)Z_STRVAL_P(row)[0];")?;
            }
            Step::Constant {
                dest,
                ref name,
                late,
            } => {
                let ce = if late { "called" } else { "NULL" };
                let symbol = match name {
                    ConstantName::Literal(name) => format!("phpc_keys[{}]", key_id(fields, name)),
                    ConstantName::Row => "Z_STR_P(row)".to_owned(),
                    ConstantName::Parameter(p) => format!("v{p}"),
                };
                writeln!(
                    c,
                    "{indent}if (!phpc_constant({ce}, {symbol}, &v{dest})) goto fallback;"
                )?;
            }
            Step::StoreIndex { index, value: src } => {
                writeln!(
                    c,
                    "{indent}add_index_long(&output, (zend_ulong){}, {});",
                    value(index),
                    value(src)
                )?;
            }
            Step::StoreKey(src) => {
                // Use the ordinary PHP dimension-write rules, including the
                // next automatic index after a negative or sparse key.
                writeln!(c, "{indent}{{")?;
                writeln!(
                    c,
                    "{indent}    zval item; ZVAL_LONG(&item, {});",
                    value(src)
                )?;
                writeln!(
                    c,
                    "{indent}    if (key) zend_symtable_update(Z_ARRVAL(output), key, &item);"
                )?;
                writeln!(
                    c,
                    "{indent}    else zend_hash_index_update(Z_ARRVAL(output), index, &item);"
                )?;
                writeln!(c, "{indent}}}")?;
            }
            Step::Append(src) => {
                writeln!(
                    c,
                    "{indent}if (add_next_index_long(&output, {}) == FAILURE) goto fallback;",
                    value(src)
                )?;
            }
            Step::Exit { dest, value: src } => {
                writeln!(c, "{indent}v{dest} = {}; goto done{dest};", value(src))?
            }
            Step::Join { dest } => writeln!(c, "{indent}done{dest}: ;")?,
            Step::Set { dest, value: src } => writeln!(c, "{indent}v{dest} = {};", value(src))?,
            Step::Binary { dest, op, args } => {
                let [a, b] = args.map(value);
                let (operator, builtin) = match op {
                    Op::Add => ("+", "__builtin_add_overflow"),
                    Op::Sub => ("-", "__builtin_sub_overflow"),
                    Op::Mul => ("*", "__builtin_mul_overflow"),
                    Op::IntDiv | Op::Rem => {
                        let helper = if matches!(op, Op::Rem) {
                            "phpc_remainder"
                        } else {
                            "phpc_divide"
                        };
                        writeln!(
                            c,
                            "{indent}if (!{helper}({a}, {b}, &v{dest})) goto fallback;"
                        )?;
                        continue;
                    }
                    Op::And => {
                        writeln!(c, "{indent}v{dest} = {a} & {b};")?;
                        continue;
                    }
                };
                if proofs.contains_key(&dest) {
                    writeln!(c, "{indent}v{dest} = {a} {operator} {b};")?;
                } else {
                    checked += 1;
                    writeln!(
                        c,
                        "{indent}if ({builtin}({a}, {b}, &v{dest})) goto fallback;"
                    )?;
                }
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
                checked += emit_steps(c, yes, &inner, json, proofs, fields)?;
                if !no.is_empty() {
                    writeln!(c, "{indent}}} else {{")?;
                    checked += emit_steps(c, no, &inner, json, proofs, fields)?;
                }
                writeln!(c, "{indent}}}")?;
            }
            Step::Each {
                array,
                keyed,
                kind,
                ref body,
            } => {
                if json.is_some() {
                    writeln!(c, "{indent}for (size_t row = 0; row < count; ++row) {{")?;
                    checked += emit_steps(c, body, &format!("{indent}    "), json, proofs, fields)?;
                    writeln!(c, "{indent}}}")?;
                    continue;
                }
                // Raw, read-only zvals. Never dereference references, invoke
                // handlers, or convert data before deciding to replay.
                writeln!(c, "{indent}{{")?;
                writeln!(c, "{indent}zval *row;\n{indent}uint32_t visited = 0;")?;
                if keyed {
                    writeln!(c, "{indent}zend_ulong index; zend_string *key;")?;
                    writeln!(
                        c,
                        "{indent}ZEND_HASH_FOREACH_KEY_VAL(v{array}, index, key, row) {{"
                    )?;
                } else {
                    writeln!(c, "{indent}ZEND_HASH_FOREACH_VAL(v{array}, row) {{")?;
                }
                match kind {
                    RowKind::String => writeln!(
                        c,
                        "{indent}    if (Z_TYPE_P(row) != IS_STRING) goto fallback;"
                    )?,
                    RowKind::Integer { slot } => {
                        writeln!(
                            c,
                            "{indent}    if (Z_TYPE_P(row) != IS_LONG) goto fallback;"
                        )?;
                        writeln!(c, "{indent}    v{slot} = Z_LVAL_P(row);")?;
                    }
                    RowKind::Tested { slot } => {
                        writeln!(
                            c,
                            "{indent}    if (Z_ISREF_P(row) || Z_TYPE_P(row) == IS_INDIRECT) goto fallback;"
                        )?;
                        writeln!(
                            c,
                            "{indent}    bool nonint{slot} = Z_TYPE_P(row) != IS_LONG;"
                        )?;
                        writeln!(c, "{indent}    if (!nonint{slot}) v{slot} = Z_LVAL_P(row);")?;
                    }
                    RowKind::Array | RowKind::StdClass => {
                        let table = if kind == RowKind::Array {
                            "Z_TYPE_P(row) == IS_ARRAY ? Z_ARRVAL_P(row) : NULL"
                        } else {
                            "phpc_properties(row)"
                        };
                        writeln!(c, "{indent}    const HashTable *fields = {table};")?;
                        writeln!(c, "{indent}    if (!fields) goto fallback;")?;
                    }
                }
                writeln!(
                    c,
                    "{indent}    if ((visited++ & 1023) == 0 && zend_atomic_bool_load_ex(&EG(vm_interrupt))) goto fallback;"
                )?;
                checked += emit_steps(c, body, &format!("{indent}    "), json, proofs, fields)?;
                writeln!(c, "{indent}}} ZEND_HASH_FOREACH_END();")?;
                writeln!(c, "{indent}}}")?;
            }
            Step::Strings {
                dest,
                op,
                ref args,
                negate,
            } => {
                let a = text_operand(&args[0], fields);
                let b = text_operand(&args[1], fields);
                let operation = match op {
                    StringOp::Starts => format!("zend_string_starts_with({a}, {b})"),
                    StringOp::Ends => format!("phpc_ends_with({a}, {b})"),
                    StringOp::Contains => format!("phpc_contains({a}, {b})"),
                    StringOp::Equal => format!("zend_string_equals({a}, {b})"),
                    StringOp::Compare => format!(
                        "zend_binary_strcmp(ZSTR_VAL({a}), ZSTR_LEN({a}), ZSTR_VAL({b}), ZSTR_LEN({b}))"
                    ),
                };
                let invert = if negate { "!" } else { "" };
                writeln!(c, "{indent}v{dest} = {invert}{operation};")?;
            }
            Step::ReadString {
                dest,
                source,
                offset,
            } => {
                if let Some(offset) = offset {
                    // Replay all negative offsets, including valid relative
                    // ones. Never manufacture a PHP warning in native code.
                    let at = value(offset);
                    writeln!(
                        c,
                        "{indent}if ({at} < 0 || (size_t){at} >= ZSTR_LEN(v{source})) goto fallback;"
                    )?;
                    writeln!(
                        c,
                        "{indent}v{dest} = (unsigned char)ZSTR_VAL(v{source})[{at}];"
                    )?;
                } else {
                    writeln!(c, "{indent}v{dest} = (zend_long)ZSTR_LEN(v{source});")?;
                }
            }
            Step::Property { dest, ref name } | Step::Table { dest, ref name } => {
                let id = key_id(fields, name);
                let (kind, read) = if matches!(step, Step::Table { .. }) {
                    ("ARRAY", "Z_ARRVAL_P")
                } else {
                    ("LONG", "Z_LVAL_P")
                };
                writeln!(c, "{indent}if (!loaded[{dest}]) {{")?;
                writeln!(
                    c,
                    "{indent}    zval *slot = phpc_slot(receiver, scope, phpc_keys[{id}], MAY_BE_{kind});"
                )?;
                writeln!(
                    c,
                    "{indent}    if (!slot || Z_TYPE_P(slot) != IS_{kind}) goto fallback;"
                )?;
                writeln!(c, "{indent}    v{dest} = {read}(slot);")?;
                writeln!(c, "{indent}    loaded[{dest}] = true;")?;
                writeln!(c, "{indent}}}")?;
            }
            Step::Lookup {
                dest,
                array,
                ref key,
                default,
            } => {
                // Zend applies PHP's numeric string rules to both kinds of text key.
                let lookup = match key {
                    ArrayKey::Literal(name) => {
                        let id = key_id(fields, name);
                        format!("zend_symtable_find(v{array}, phpc_keys[{id}])")
                    }
                    ArrayKey::StringParam(slot) => format!("zend_symtable_find(v{array}, v{slot})"),
                    ArrayKey::Index(index) => format!(
                        "zend_hash_index_find(v{array}, (zend_ulong){})",
                        value(*index)
                    ),
                };
                writeln!(c, "{indent}zval *item{dest} = {lookup};")?;
                writeln!(
                    c,
                    "{indent}if (item{dest} && Z_TYPE_P(item{dest}) == IS_LONG) v{dest} = Z_LVAL_P(item{dest});"
                )?;
                if let Some(n) = default {
                    writeln!(
                        c,
                        "{indent}else if (!item{dest} || Z_TYPE_P(item{dest}) == IS_NULL) v{dest} = {};",
                        value(Value::Literal(n))
                    )?;
                }
                writeln!(c, "{indent}else goto fallback;")?;
            }
            Step::Field { dest, ref key } => {
                if let Some(plan) = json {
                    let offset = plan
                        .fields
                        .iter()
                        .position(|f| f.name == *key)
                        .expect("validated field");
                    writeln!(c, "{indent}v{dest} = values[2 * row + {offset}];")?;
                    continue;
                }
                let id = key_id(fields, key);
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
                checked += emit_steps(c, body, &format!("{indent}    "), json, proofs, fields)?;
                writeln!(c, "{indent}}}")?;
            }
        }
    }
    Ok(checked)
}

// How the helper receives one argument. Every entry point parses with the
// same Zend rules, then hands typed values to one shared kernel body.
#[derive(Clone, Copy, PartialEq)]
enum Param {
    // Checked by the kernel body itself: no coercion at the boundary.
    Raw,
    Long,
    NullableLong,
    Str,
    Array,
}

// Zend compiles a call to an internal function with frameless handlers for
// this many arguments as one FRAMELESS_ICALL opcode: no call frame, no SEND
// opcodes and no argument copies.
const FRAMELESS_ARGS: usize = 3;

fn emit_kernel(
    c: &mut String,
    i: usize,
    kernel: &Kernel,
    body: &IntegerBody,
    guards: &str,
    fields: &mut BTreeMap<String, usize>,
) -> std::fmt::Result {
    let n = kernel.params.len();
    let result_type = match body.result {
        RegionResult::Integer(_) if body.effects.returns_bool => "_IS_BOOL",
        RegionResult::Integer(_) => "IS_LONG",
        RegionResult::Array => "IS_ARRAY",
    };
    // Implicit captures and loop inputs have no PHP type declaration at
    // the helper boundary. Never ask Zend to coerce them into integers.
    let guarded_from = if body.reduction_index.is_some() {
        0
    } else {
        n - body.closure.map_or(0, |c| c.captures)
    };
    let params: Vec<Param> = (0..n)
        .map(|p| {
            if p >= guarded_from || body.mixed.contains(&p) {
                Param::Raw
            } else if body.nullable.contains(&p) {
                Param::NullableLong
            } else if body.array_param == Some(p) {
                Param::Array
            } else if body.strings.contains(&p) {
                Param::Str
            } else {
                Param::Long
            }
        })
        .collect();
    writeln!(
        c,
        "ZEND_BEGIN_ARG_WITH_RETURN_TYPE_INFO_EX(phpc_args_{i}, 0, {n}, {result_type}, 1)"
    )?;
    for (p, param) in params.iter().enumerate() {
        let (kind, nullable) = match param {
            Param::Raw => {
                writeln!(c, "    ZEND_ARG_INFO(0, arg{p})")?;
                continue;
            }
            Param::Long => ("IS_LONG", 0),
            Param::NullableLong => ("IS_LONG", 1),
            Param::Str => ("IS_STRING", 0),
            Param::Array => ("IS_ARRAY", 0),
        };
        writeln!(c, "    ZEND_ARG_TYPE_INFO(0, arg{p}, {kind}, {nullable})")?;
    }
    writeln!(c, "ZEND_END_ARG_INFO()")?;
    let slot_type = |slot: usize| {
        if body.array_param == Some(slot) || body.tables.contains(&slot) {
            "HashTable *"
        } else if body.strings.contains(&slot) {
            "zend_string *"
        } else {
            "zend_long "
        }
    };
    // The parsed arguments, as the kernel body's parameters and as the
    // matching argument list. 'caller' is the PHP frame that made the call.
    let mut formals = String::new();
    let mut actuals = String::new();
    for (p, param) in params.iter().enumerate() {
        if *param == Param::Raw {
            write!(formals, ", zval *raw{p}")?;
            write!(actuals, ", raw{p}")?;
            continue;
        }
        write!(formals, ", {}v{p}", slot_type(p))?;
        write!(actuals, ", v{p}")?;
        if *param == Param::NullableLong {
            write!(formals, ", bool nonint{p}")?;
            write!(actuals, ", nonint{p}")?;
        }
    }
    writeln!(
        c,
        "static zend_always_inline void phpc_kernel_{i}(zval *return_value, zend_execute_data *caller{formals}) {{"
    )?;
    for slot in 0..body.slots {
        if slot < n && params[slot] != Param::Raw {
            continue;
        }
        writeln!(c, "    {}v{slot};", slot_type(slot))?;
    }
    for p in &body.mixed {
        if Some(*p) == body.array_param {
            continue;
        }
        writeln!(c, "    bool nonint{p};")?;
    }
    if body.result == RegionResult::Array {
        writeln!(c, "    zval output; ZVAL_UNDEF(&output);")?;
    }
    if body.effects.intermediate_array {
        writeln!(c, "    zval scratch; ZVAL_UNDEF(&scratch);")?;
    }
    for p in guarded_from..n {
        writeln!(c, "    if (Z_TYPE_P(raw{p}) != IS_LONG) goto fallback;")?;
        writeln!(c, "    v{p} = Z_LVAL_P(raw{p});")?;
    }
    for (used, name) in [
        (body.effects.uses_constant, "constant"),
        (body.effects.requires_is_int, "is_int"),
        (body.effects.uses_strlen, "strlen"),
        (body.effects.uses_ord, "ord"),
    ] {
        if used {
            writeln!(
                c,
                r#"    if (!phpc_internal(ZEND_STRL("{name}"))) goto fallback;"#
            )?;
        }
    }
    for name in &body.effects.string_builtins {
        writeln!(
            c,
            r#"    if (!phpc_internal(ZEND_STRL("{name}"))) goto fallback;"#
        )?;
    }
    for p in &body.mixed {
        if Some(*p) == body.array_param {
            writeln!(c, "    if (Z_TYPE_P(raw{p}) != IS_ARRAY) goto fallback;")?;
            writeln!(c, "    v{p} = Z_ARRVAL_P(raw{p});")?;
            continue;
        }
        writeln!(c, "    if (Z_ISREF_P(raw{p})) goto fallback;")?;
        writeln!(c, "    nonint{p} = Z_TYPE_P(raw{p}) != IS_LONG;")?;
        writeln!(c, "    if (!nonint{p}) v{p} = Z_LVAL_P(raw{p});")?;
    }
    c.push_str(guards);
    if body.result == RegionResult::Array {
        // Grow on demand, even if the caller passes a huge loop bound.
        writeln!(c, "    array_init(&output);")?;
    }
    if body.reduction_index.is_some() {
        writeln!(
            c,
            "    if (v0 > 65536 || zend_atomic_bool_load_ex(&EG(vm_interrupt))) goto fallback;"
        )?;
    }
    emit_region(c, i, &kernel.name, body, None, fields)?;
    if body.reduction_index.is_some() {
        // Also cover the tail after the last periodic loop poll.
        writeln!(
            c,
            "    if (zend_atomic_bool_load_ex(&EG(vm_interrupt))) goto fallback;"
        )?;
    }
    writeln!(
        c,
        "    if (trace_enabled) fprintf(stderr, \"phpc_native_{i} native\\n\");"
    )?;
    if body.effects.intermediate_array {
        writeln!(c, "    zval_ptr_dtor(&scratch);")?;
    }
    match body.result {
        RegionResult::Integer(src) if body.effects.returns_bool => {
            writeln!(c, "    RETURN_BOOL({});", value(src))?
        }
        RegionResult::Integer(src) => writeln!(c, "    RETURN_LONG({});", value(src))?,
        RegionResult::Array => writeln!(c, "    RETURN_COPY_VALUE(&output);")?,
    }
    writeln!(
        c,
        "fallback:\n    if (trace_enabled) fprintf(stderr, \"phpc_native_{i} fallback\\n\");"
    )?;
    if body.effects.intermediate_array {
        writeln!(c, "    if (!Z_ISUNDEF(scratch)) zval_ptr_dtor(&scratch);")?;
    }
    if body.result == RegionResult::Array {
        writeln!(c, "    if (!Z_ISUNDEF(output)) zval_ptr_dtor(&output);")?;
    }
    writeln!(c, "    RETURN_NULL();\n}}")?;

    // Ordinary entry: dynamic calls, observed calls and PHP before 8.4.
    writeln!(c, "PHP_FUNCTION(phpc_native_{i}) {{")?;
    for (p, param) in params.iter().enumerate() {
        match param {
            Param::Raw => writeln!(c, "    zval *raw{p};")?,
            Param::NullableLong => writeln!(c, "    zend_long v{p}; bool nonint{p};")?,
            _ => writeln!(c, "    {}v{p};", slot_type(p))?,
        }
    }
    if n == 0 {
        writeln!(c, "    ZEND_PARSE_PARAMETERS_NONE();")?;
    } else {
        writeln!(c, "    ZEND_PARSE_PARAMETERS_START({n}, {n})")?;
        for (p, param) in params.iter().enumerate() {
            let parse = match param {
                Param::Raw => format!("Z_PARAM_ZVAL(raw{p})"),
                Param::NullableLong => format!("Z_PARAM_LONG_OR_NULL(v{p}, nonint{p})"),
                Param::Long => format!("Z_PARAM_LONG(v{p})"),
                Param::Str => format!("Z_PARAM_STR(v{p})"),
                Param::Array => format!("Z_PARAM_ARRAY_HT(v{p})"),
            };
            writeln!(c, "        {parse}")?;
        }
        writeln!(c, "    ZEND_PARSE_PARAMETERS_END();")?;
    }
    writeln!(
        c,
        "    phpc_kernel_{i}(return_value, execute_data->prev_execute_data{actuals});\n}}"
    )?;
    if n > FRAMELESS_ARGS {
        return Ok(());
    }
    // Frameless entry for a call that Zend resolves at compile time. The
    // caller's frame stays current, so it is the frame that made the call.
    // Zend only selects it for an unobserved call with exactly n arguments.
    writeln!(
        c,
        "#if PHP_VERSION_ID >= 80400\n#define PHPC_FRAMELESS_{i} 1\nZEND_FRAMELESS_FUNCTION(phpc_native_{i}, {n}) {{"
    )?;
    for (p, param) in params.iter().enumerate() {
        let arg = p + 1;
        match param {
            Param::Raw => writeln!(c, "    zval *raw{p}; Z_FLF_PARAM_ZVAL({arg}, raw{p});")?,
            Param::Long => writeln!(c, "    zend_long v{p}; Z_FLF_PARAM_LONG({arg}, v{p});")?,
            Param::NullableLong => writeln!(
                c,
                "    zend_long v{p}; bool nonint{p}; Z_FLF_PARAM_LONG_OR_NULL({arg}, nonint{p}, v{p});"
            )?,
            Param::Str => writeln!(
                c,
                "    zend_string *v{p}; zval str{p}; Z_FLF_PARAM_STR({arg}, v{p}, str{p});"
            )?,
            Param::Array => writeln!(
                c,
                "    HashTable *v{p}; zval *array{p}; Z_FLF_PARAM_ARRAY({arg}, array{p}); v{p} = Z_ARRVAL_P(array{p});"
            )?,
        }
    }
    writeln!(
        c,
        "    phpc_kernel_{i}(return_value, EG(current_execute_data){actuals});"
    )?;
    if params.iter().any(|param| *param != Param::Raw) {
        writeln!(c, "flf_clean:")?;
        for (p, param) in params.iter().enumerate() {
            if *param == Param::Str {
                writeln!(c, "    Z_FLF_PARAM_FREE_STR({}, str{p})", p + 1)?;
            }
        }
        writeln!(c, "    ;")?;
    }
    writeln!(
        c,
        "}}\nstatic const zend_frameless_function_info phpc_frameless_{i}[] = {{\n    {{ ZEND_FRAMELESS_FUNCTION_NAME(phpc_native_{i}, {n}), {n} }},\n    {{ 0 }},\n}};\n#endif"
    )
}

// Reuse the object loop IR with validated field bounds. No PHP-visible
// values are created until all checks pass.
fn emit_json(
    c: &mut String,
    i: usize,
    name: &str,
    plan: &JsonPlan,
    consumer: &IntegerBody,
    fields: &mut BTreeMap<String, usize>,
) -> std::fmt::Result {
    let literal = |name: &str| {
        let bytes: String = name.bytes().map(|b| format!("\\x{b:02x}")).collect();
        format!("ZEND_STRL(\"{bytes}\")")
    };
    let field = |f: &JsonField| format!("{{ {}, {}, {} }}", literal(&f.name), f.min, f.max);
    writeln!(
        c,
        r#"static bool phpc_compute_{i}(zend_string *json, zend_long *total) {{
    static const phpc_json_schema schema = {{
        {}, {}, {},
        {{ {}, {} }},
        {}, {}
    }};
    zend_long *values = NULL;
    size_t count;"#,
        literal(&plan.list),
        plan.min_rows,
        plan.max_rows,
        field(&plan.fields[0]),
        field(&plan.fields[1]),
        field(&plan.option),
        plan.default_option
    )?;

    // Slot 0 was the array. Slot 1 is the checked optional integer.
    for slot in 1..consumer.slots {
        writeln!(c, "    zend_long v{slot};")?;
    }
    c.push_str(
        r#"    if (!phpc_json_ready || ZSTR_LEN(json) > 1048578 ||
        zend_atomic_bool_load_ex(&EG(vm_interrupt))) goto fallback;
    values = safe_emalloc(schema.max_rows, 2 * sizeof(zend_long), 0);
    if (!phpc_json_read(json, &schema, values, &count, &v1) ||
        zend_atomic_bool_load_ex(&EG(vm_interrupt))) goto fallback;
"#,
    );
    let RegionResult::Integer(total) = consumer.result else {
        unreachable!("JSON consumers must be integer reductions")
    };
    emit_region(c, i, name, consumer, Some(plan), fields)?;
    writeln!(
        c,
        r#"    efree(values);
    *total = {};
    return true;
fallback:
    if (values) efree(values);
    return false;
}}"#,
        value(total)
    )
}

// Both PHP entry points share one decoder and reduction. Keep side effects
// such as writing to stdout outside the speculative computation.
fn emit_json_entry(
    c: &mut String,
    i: usize,
    decoder: usize,
    key: Option<&str>,
    responses: &[&str],
) -> std::fmt::Result {
    let (result_type, guard) = if key.is_some() {
        ("IS_STRING", "phpc_has_encoder && ")
    } else {
        ("IS_LONG", "")
    };
    writeln!(
        c,
        r#"ZEND_BEGIN_ARG_WITH_RETURN_TYPE_INFO_EX(phpc_args_{i}, 0, 1, {result_type}, 1)
    ZEND_ARG_TYPE_INFO(0, json, IS_STRING, 0)
ZEND_END_ARG_INFO()
PHP_FUNCTION(phpc_native_{i}) {{
    zend_string *json;
    zend_long total;
    ZEND_PARSE_PARAMETERS_START(1, 1)
        Z_PARAM_STR(json)
    ZEND_PARSE_PARAMETERS_END();"#
    )?;
    if !responses.is_empty() {
        // Only generated wrappers for this specific decoder can elide the
        // repeated native attempt. Returning NULL preserves the PHP frame.
        writeln!(
            c,
            "    zend_string *caller = phpc_json_caller(execute_data);"
        )?;
        for name in responses {
            let bytes: String = name.bytes().map(|b| format!("\\x{b:02x}")).collect();
            writeln!(
                c,
                r#"    if (caller && zend_string_equals_literal(caller, "{bytes}")) {{
        if (trace_enabled) fprintf(stderr, "phpc_native_{i} replay\n");
        RETURN_NULL();
    }}"#
            )?;
        }
    }
    writeln!(
        c,
        r#"    if ({guard}phpc_compute_{decoder}(json, &total)) {{
        if (trace_enabled) fprintf(stderr, "phpc_native_{i} native\n");"#
    )?;
    if let Some(key) = key {
        // The parser admits only ASCII identifiers in these literals.
        writeln!(
            c,
            r#"        RETURN_STR(phpc_json_line(ZEND_STRL("{{\"{key}\":"), total));"#
        )?;
    } else {
        writeln!(c, "        RETURN_LONG(total);")?;
    }
    writeln!(
        c,
        r#"    }}
    if (trace_enabled) fprintf(stderr, "phpc_native_{i} fallback\n");
    RETURN_NULL();
}}"#
    )
}

#[cfg(test)]
mod tests;

# Hybrid PHP compiler

Keep a normal PHP development loop. At build time, compile functions whose behavior we can prove, and keep Zend responsible for everything else. The eventual deliverable is a per-platform executable containing native code, the matching runtime, compiled PHP modules and application resources.

## 1. Prove the boundary

Start with one CLI script. Use PHP's own parser to validate it. A Rust compiler recognizes a small grammar for pure functions in a strict file, emits a PHP extension in C, and builds it with the host compiler. PHP still owns the public function, including parameter names, coercion at call sites, and the declared return type. This lets indirect calls enter the same function as direct calls.

Use checked integer operations. On overflow, resume the original expression in Zend so PHP decides whether the result becomes a float and whether the caller sees a TypeError. Only replay expressions known to have no side effects. Leave unrecognized code in the VM. Never lower arbitrary source text into C.

The initial prototype compares stdout and exit status with the same PHP CLI configuration. Its tests cover operand order, overflow, dynamic dispatch, Zend-only scripts and reuse of compiled output. A separate trace confirms which calls ran natively.

## 2. Establish compatibility before widening the grammar

### Verified on macOS with PHP CLI 8.4.29 and `-n`

The original runner launched a temporary `main.php`. A native call succeeded, but file constants and reflection exposed the temporary path and a sibling require failed from a different working directory. PHP now opens the original entry. For native runs only, the extension intercepts `zend_compile_file` once for the primary script and supplies the rewritten scanner buffer. PHP keeps its own path resolution and included-file bookkeeping. Zend-only runs need no extension.

- Differential fixtures match stock PHP for file, directory and line constants, function reflection ranges, CLI paths and arguments, and an overflow TypeError's file, line and trace. Dispatch traces independently verify native execution and fallback.
- Hybrid and Zend-only runs preserve the caller's working directory, include search order, nested includes, `require_once __FILE__` and a nonzero exit status. An included file calls a native entry function.
- Scripts with `__halt_compiler()` stay in Zend to preserve payload offsets. Wrappers preserve line breaks but change byte positions.
- Reusable builds omit the hook. The demo runs twice after removing the input and moving the build directory. Its entry identity follows the moved `main.php`. Relocating a dependency tree or packaging assets remains open.

### Next compatibility work

- Test namespaces, helper collisions across included files, dynamically constructed names and Composer autoloading. Extend trace and reflection coverage beyond the current fixtures. Validate the hook on other PHP versions and configurations before claiming support.
- Introduce a small typed IR with source locations and explicit operations for checked arithmetic and fallback. Require a differential fixture for each new rule. Exercise 64-bit boundaries, weak callers and exceptions.
- Compare generated wrappers with a Zend-level dispatch hook. Keep the simpler mechanism unless measurements or correctness require a switch.
- Benchmark release builds against stock PHP with cold CLI, warm OPcache and JIT measured separately. Record build time, artifact size, startup, throughput, latency percentiles and failures. Include a dynamic-only control to expose overhead.

## 3. Persist the VM portion

Investigate a version-pinned Zend loader that can run compiled modules with the source tree removed. The OPcache disk cache depends on engine layout and paths. A cache hit alone does not establish a distributable format. Test relocation, corrupt input and build mismatches before choosing a format. Keep compilation available for generated PHP where required.

## 4. Package a real application

Bundle the matching runtime, native modules, extensions, VM payload and assets for one OS and architecture. Keep secrets and writable state outside the bundle. Verify on a clean host without PHP or Composer installed. Start with a Composer CLI, then a small Laravel route using container resolution, reflection and a Blade view. Compare with the original application before expanding support.

## Decisions to revisit

The initial C backend makes Zend interop observable with the local toolchain. Evaluate Cranelift or LLVM once the IR and workload justify it. A native call for one addition may cost more than the addition itself. Optimize larger regions only with evidence. Portable bytecode, full PHP compatibility and speedups are open research questions.

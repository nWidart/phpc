# Hybrid PHP compiler

Keep a normal PHP development loop. At build time, compile functions whose behavior we can prove, and keep Zend responsible for everything else. The eventual deliverable is a per-platform executable containing native code, the matching runtime, compiled PHP modules and application resources.

## 1. Prove the boundary

Start with one CLI script. Use PHP's own parser to validate it. A Rust compiler recognizes a small grammar for pure functions in a strict file, emits a PHP extension in C, and builds it with the host compiler. PHP still owns the public function, including parameter names, coercion at call sites, and the declared return type. This lets indirect calls enter the same function as direct calls.

Use checked integer operations. On overflow, resume the original expression in Zend so PHP decides whether the result becomes a float and whether the caller sees a TypeError. Only replay expressions known to have no side effects. Leave unrecognized code in the VM. Never lower arbitrary source text into C.

Exit criteria

- Compare stdout and exit status to the same PHP CLI with the same configuration.
- Prove native execution with a trace independent of the result. Cover operand order, overflow, dynamic dispatch and a file with no eligible functions.
- Reuse the compiled output without running the build again. Document tooling and current semantic gaps.

## 2. Establish compatibility before widening the grammar

- Preserve original file identity and line numbers. Test relative includes, magic constants, traces, reflection, namespaces, symbol collisions, and Composer autoloading.
- Introduce a small typed IR with source locations and explicit operations for checked arithmetic and fallback. Require a differential fixture for each new rule. Exercise 64-bit boundaries, weak callers and exceptions.
- Compare generated wrappers with a Zend-level dispatch hook. Keep the simpler mechanism unless measurements or correctness require a switch.
- Benchmark release builds against stock PHP with cold CLI, warm OPcache and JIT measured separately. Record build time, artifact size, startup, throughput, latency percentiles and failures. Include a dynamic-only control to expose overhead.

## 3. Persist the VM portion

Investigate a version-pinned Zend loader that can run compiled modules with the source tree removed. The OPcache disk cache depends on engine layout and paths. A cache hit alone does not establish a distributable format. Test relocation, corrupt input and build mismatches before choosing a format. Keep compilation available for generated PHP where required.

## 4. Package a real application

Bundle the matching runtime, native modules, extensions, VM payload and assets for one OS and architecture. Keep secrets and writable state outside the bundle. Verify on a clean host without PHP or Composer installed. Start with a Composer CLI, then a small Laravel route using container resolution, reflection and a Blade view. Compare with the original application before expanding support.

## Decisions to revisit

The initial C backend makes Zend interop observable with the local toolchain. Evaluate Cranelift or LLVM once the IR and workload justify it. A native call for one addition may cost more than the addition itself. Optimize larger regions only with evidence. Portable bytecode, full PHP compatibility and speedups are open research questions.

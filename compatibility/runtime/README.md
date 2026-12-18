# Runtime observations

The [ordinary driver](../README.md) compares exit codes and both output
streams byte for byte. It keeps different memory readings and extension
counts as strict failures. This separate audit checks the PHP expectations
and measures the differences for a pinned set of tests. It cannot change
a result in the main report.

Use a trusted PHP source checkout matching PHP 8.3.38 or 8.4.29 on PATH
with matching php-config and a release build. These tests deliberately
exhaust memory and one requests an unlimited PHP memory limit. Use an
isolated test environment with external resource limits, no network and
no credentials. The audit checks source hashes before running the cases.

~~~sh
python3 -B compatibility/runtime/audit.py --php-src "$PHP_SRC"
python3 -B compatibility/runtime/audit.py --php-src "$PHP_SRC" --files
~~~

Each row reports its strict verdict and paired observations in stock, VM
order. A successful audit means the following checks held in addition to
every PHPT expectation. All cases require stock and `phpc run` to match
exactly. VM exit status and stderr must match too.

- `017` checks the two extra ordinary modules and one extra Zend extension.
  The VM loads phpc and Zend OPcache. PHP lists OPcache in both inventories.
  Every other output byte must match. A Rust integration test checks the
  full sorted module names with a moved bundle.
- `memory_get_peak_usage` requires positive, nondecreasing allocation peaks
  within the allocator's real peak and a peak increase after allocation.
  The CLI compiles source and the VM loads bytecode. Their temporary
  allocations differ.
- Both unserialize tests set their limits relative to current usage.
  The reported limit must cover both buffers plus the requested headroom
  and stay below the initial ceiling. The failed allocation size, absolute
  filename, line and remaining text must agree exactly. The offline
  `memory-limit.phpt` fixture also compares a fixed limit byte for byte.
- PHP 8.4's `fibers/gh19983` must match every byte, including the failed
  allocation and source line. The offline `fiber-lifetime.phpt` test checks
  destructor order on both releases without exhausting memory.

An unexpected result or missing case exits nonzero. The offline CI gate
runs the negative controls in `test_audit.py` without an upstream checkout.

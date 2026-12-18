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

## Controlled local VM experiments

[probe.py](probe.py) investigates the four stable cases on each release.
Use the same isolation and matched tools as above. It runs serially, checks
the four source hashes, packs each input with `--local`, and uses a unique
temporary directory per experiment. It executes memory exhaustion tests
multiple times. The probe prints JSON and never modifies a strict report.

~~~sh
python3 -B compatibility/runtime/probe.py --php-src "$PHP_SRC" --phpc "$PHPC"
python3 -B -m unittest discover -s compatibility/runtime
~~~

### Observed differences

The following readings reproduced the eight strict failures from the local build `91ec255`
on macOS with the release binary SHA-256
`513e4db3c229733f366c3a8b69257a297df6b9ccba5ac09f39acadec9bb9f410`.
The original reports also had exact `phpc run` matches in all eight.
Absolute readings depend on the build, environment and path lengths.
Memory is in bytes. Deltas are VM minus stock.

| PHP | Case | Stock | VM | Delta |
| --- | --- | ---: | ---: | ---: |
| 8.3.38 | 017 (ordinary / Zend) | 62 / 0 | 64 / 1 | +2 / +1 |
| 8.4.29 | 017 (ordinary / Zend) | 62 / 0 | 64 / 1 | +2 / +1 |
| 8.3.38 | First / third peak | 430376 / 430376 | 394536 / 394760 | −35840 / −35616 |
| 8.4.29 | First / third peak | 430384 / 430384 | 394536 / 394760 | −35848 / −35624 |
| 8.3.38 | 007 limit | 88508136 | 88507648 | −488 |
| 8.4.29 | 007 limit | 88508144 | 88507648 | −496 |
| 8.3.38 | 008 limit | 109479784 | 109479168 | −616 |
| 8.4.29 | 008 limit | 109479792 | 109479168 | −624 |

### Isolating the cause

Each control uses the same absolute entry path within a case. `loaded`
loads OPcache with CLI caching disabled. `cold` enables a fresh PHP file
cache and compiles the source. Before `warm`, the probe replaces its
temporary source with `exit(42)` so a cache miss fails the experiment.
No phpc extension participates in those PHP controls.

* **Inventory.** Loading OPcache alone gives 63 / 1 in all three controls.
  A second script compares the complete sorted ordinary and Zend names
  and checks its counts against 017. Only `Zend OPcache` joins both lists,
  and only the VM adds `phpc` to the ordinary list. Both are loaded by
  [the launcher](../../src/launch.rs). Hiding either would misreport the runtime.
* **Peak.** Loading OPcache alone leaves the memory transcripts unchanged.
  Cold compilation increases the first peak to 461768 / 461776 respectively.
  Warm PHP gives 393184 then 393408 on both releases, reproducing the VM's
  224-byte increase between readings. All real peaks are 2097152 and the
  PHPT's final comparison is true. In a separate script, resetting the peak
  before the same million-element range gives identical live and peak growth
  of 16793680 in all configurations. Freeing the array leaves the peak in
  place and resetting it returns to baseline. The initial difference reflects
  the work performed before the script runs.
* **Unserialize.** Both scripts add headroom to `memory_get_usage()`, so
  the limit difference measures the live allocation difference directly.
  Cold PHP gives 88506832 / 109478480 for 007 / 008. Warm PHP gives
  88506296 / 109477816. The VM exceeds warm PHP by 1352 in both cases,
  exactly as for the first peak. All diagnostics request 33570816 bytes
  at line 7 / 9 respectively, with exit 255, empty stderr and matching paths.
  Replacing the expressions with fixed 85 / 105 MiB limits while preserving
  source length and line numbers makes stock and VM byte-identical.
* **Why 008 differs by another 128 bytes.** Adding 107 spaces to 007
  raises the stock limit by 128 and leaves the VM unchanged. This equalizes
  live usage with 008 after subtracting the 20 MiB headroom difference.
  PHP's `zend_stream_fixup` in `Zend/zend_stream.c` allocates the source
  length plus 32 bytes of read-ahead. For 219 and 326 source bytes the
  requests land in the 256 and 384 byte bins in `Zend/zend_alloc_sizes.h`.
  [vm_prepare](../../src/vm.c) supplies a fixed fallback buffer for cached code.

These observations give no evidence of incorrect peak tracking or an
incorrect failed allocation. Adjusting counters, padding allocations or
normalizing output would mask real differences. The eight verdicts stay FAIL.

### CLI identity corrections

At `91ec255`, changing only `variables_order` to `GPC` for the warm and VM controls
reduces the VM excess from 1352 to 144 bytes in all three memory cases
on both releases. This implicates server-variable setup. The experiment
does not assign each byte to a particular allocation.

The `server_default` and `server_gpc` probes report field identities without
printing paths. Both releases exposed two discrepancies in local VM mode.

* By default stock sets `PATH_TRANSLATED` to the entry, as it does
  `SCRIPT_FILENAME`. The VM leaves it pointing to the temporary launcher.
* With `variables_order=GPC`, stock omits all four fields. The VM adds
  `PHP_SELF`, `SCRIPT_NAME` and `SCRIPT_FILENAME` anyway.

PHP CLI registers the four names in `sapi_cli_register_variables`.
[vm_set_entry](../../src/vm.c) now updates only the fields PHP registered,
including `PATH_TRANSLATED`. The probe requires both server observations
to match stock. The [entry fixture](../fixtures/paths.phpt) checks all four
values against `__FILE__`. The [GPC fixture](../files/server-gpc.phpt)
checks that all four fields stay absent.

On PHP 8.3.38 and 8.4.29 both fixtures failed before this change and
passed afterward in local, relocatable and moved file-backed modes.
The default entry check also passed on the PHP 8.4.29 embedded executable.
The embedded profile does not accept a GPC override. The eight original
module and memory differences remain visible.

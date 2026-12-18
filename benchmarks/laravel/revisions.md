# Laravel source revisions and Blade costs

**Result:** All five framework source trees, including the tagged 13.48.0 release, passed the source pin and behavior checks. In warm nested Blade views on the ten-change fork, removing escape calls and loop state together saved 226.94 µs of a 283.83 µs render. Those controls are diagnostics only and are not applied to compiled applications.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29. Laravel 13.46.0, 13.48.0 at `f0d2a18ff7` and three benchmark revisions.\
**Status:** Current.

The HTTP and DI options check the bytes of the framework files they depend on. All four 13.48.0 trees report the same version. The release tag and benchmark baseline already differ in `Collections/Arr.php`. The two optimized trees also change `Routing/Route.php`, and the last changes `Pipeline/Pipeline.php`. The [source pins](../../src/laravel/pins.rs) record differences from 13.46.0. The regular Composer path needs none of these pins.

| Framework source | Empty controller exclusions handled by | Verified builds |
|---|---|---|
| 13.46.0 | phpc with gather | Reusable |
| v13.48.0 at f0d2a18ff7 | phpc with gather | Reusable and standalone VM |
| Benchmark base 3add6c500f | phpc with gather | Reusable |
| Eight changes fc7f156e5c | Framework | Reusable |
| Ten changes 45ae7ca5a6 | Framework | Reusable and standalone VM |

The optimized Store removed a Collection import. On both earlier experimental fork builds, the [flash probe](check_flash.php) produced correct output with zero shortcuts. The fully qualified guard now hits exactly twice across nine cases on every staged build. Absent and already empty metadata qualify. Nonempty, ambiguous or malformed values retain framework behavior. The [revision driver](check_revision.py) checks this count, compares 20 probes against each matching reference and checks whether the staged Route file changed. The 10-request JSON and Blade runs each require 10 flash hits and 10 dispatches of each application method, with the final response compared to stock. Standalones must also load the Router and Store VM modules.

On PHP 8.4.29, macOS arm64, all five comparisons passed. A separate ten-request JSON trace on each staged build showed 19 native middleware resolutions and 20 visits to the first lazy continuation. Both VM executables packaged 4,819 vendor modules. Their build inputs were moved away before execution with an empty PATH. Separate build attempts rejected a release Arr combined with the ten-change Route and a one-line edit to the ten-change Store. The checks cover selected source files and fixture behavior. They make no claims about arbitrary vendor updates or extensions.

## Reproduce

Use the [Laravel fixture](../../examples/frameworks/README.md) with the selected installed framework tree and matching dependencies. Use disposable copies of the same installation for `stock` and `package`. Keep output and writable directories outside them. Add `--framework-exclusions` for the two optimized revisions. Omit the standalone steps and its argument for a reusable-only comparison.

```sh
flags=actions,session,cookies,history,transients,routes,wire,guards,factories,injected,gather,cors,pipeline,dispatch
target/release/phpc build --composer --laravel-http="$flags" "$stock/request.php" "$out/build"
target/release/phpc standalone --composer-vm --laravel-http="$flags" "$package/request.php" "$out/worker"
mv "$package" "$out/hidden"
python3 -B benchmarks/laravel/check_revision.py "$stock" "$out/build" --standalone "$out/worker"
export PHPC_STATE_DIR="$(mktemp -d)"
export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
php -n -d extension="$out/build/native.so" benchmarks/laravel/blade_cost.php "$out/build/app" > "$out/blade.json"
```

## Warm nested views

The [diagnostic](blade_cost.php) renders 40 orders with 10 lines each, printing the parent iteration, line index and value. That calls the escape helper 1,200 times. The controls print only known integers. Raw output would be unsafe for untrusted strings, and ordinary foreach lacks general Blade loop state. Neither change is applied to compiled applications.

Each run warms the four templates, checks the generated call counts and compares every rendered byte with independently constructed HTML. Forty balanced rounds of 25 renders per case produced 4,000 verified renders per tree. Timing includes view creation, file lookup and rendering, excluding verification, startup and request handling. PHP CLI used `-n` with the staged extension. One-minute host load was 16.68 across 16 logical CPUs. These are separate processes per revision with four interleaved controls inside each process. Use paired differences within a revision to guide profiling.

| Ten-change fork, µs | Median | p95 | Maximum | Paired median saving |
|---|---:|---:|---:|---:|
| Blade | 283.83 | 315.33 | 401.79 | — |
| Raw integer echoes | 142.88 | 163.00 | 281.25 | 139.46 |
| Ordinary foreach with escaping | 189.23 | 214.79 | 317.50 | 94.81 |
| Both controls | 57.13 | 66.75 | 197.00 | 226.94 |

All three controls won every round on each tree. On the benchmark baseline, removing escape calls saved 145.79 µs and replacing loop state saved 167.56 µs. On the release these figures were 148.90 and 168.27 µs. The fork shifts the larger remaining cost to escaping. The effects overlap and include helper dispatch and integer conversion. A future integer optimization needs to honor the live encoder and demonstrate an improvement on a complete web response.

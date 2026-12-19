# PHP 8.4.29 core extensions

**132 of 138 tests matched stock in all three modes.** Stock PHP and
`phpc run` agreed on all 133 executed tests. The relocatable VM and linked
embedded program each executed 132 of them. All 132 matched stock exit
status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1. It recorded one strict failure and five unsupported
cases. No cases were skipped, timed out or counted as expectation-only
matches.

| Extension | Selected | Strict passes | Failed | Unsupported |
| --- | ---: | ---: | ---: | ---: |
| bcmath | 4 | 4 | 0 | 0 |
| ctype | 4 | 2 | 0 | 2 |
| filter | 7 | 7 | 0 | 0 |
| hash | 67 | 67 | 0 | 0 |
| json | 7 | 7 | 0 | 0 |
| tokenizer | 49 | 45 | 1 | 3 |

## Diagnostics and unsupported cases

The failure was `ext/tokenizer/tests/PhpToken_final_constructor.phpt`.
A subclass overrides the final `PhpToken::__construct()`. Stock and `run`
exited 255 with the expected fatal error on line 4. Pack exited 255
without a bundle and matched the stock diagnostic exactly. The embedded
link step also exited 255 with the same fatal error. Neither target
executed. The [verdict rules](../../verdicts.py) require a VM-only failure
for `EXPECTED_REJECTION`, so this case remains `FAIL`.

The driver rejected five tests before execution because their `INI`
sections fall outside the embedded runtime profile:

| Directive | Tests |
| --- | --- |
| `error_reporting` | `ext/ctype/tests/001.phpt`, `ext/ctype/tests/bug25745.phpt` |
| `short_open_tag` | `ext/tokenizer/tests/no_inline_html_split.phpt`, `php_tag_only.phpt`, `php_tag_only_2.phpt` |

All other stock exits were zero. These results measure agreement on the
selected inputs. They do not measure native dispatch or agreement on the
deferred cases.

## Frozen SDK result

The offline run on 2026-12-19 took 55 minutes, from 19:17 to 20:11 UTC.
It used macOS 27.2.1 arm64 under heavy shared load, with load averages
above 100. Timing is not a performance result.

The run used the [driver](../../phpt.py) at
`7339e8f4ae7ac97a55ac6b713748094d94d7f099`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It used one job,
a 30-second timeout and no automatic extensions. A shared two-slot lock
serialized it with other local census runs.

Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The SDK fingerprint matched the frozen census. The
raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged.

## Selection and manual review

The pool was the `core-extensions` scope of the unmerged candidate list
from #322 at `53a1c404f2c85ef0f85f1941bf03a5c07fa963ed`. It held 481 previously
unmeasured paths from php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). The rule and pins were
fixed before measurement. Every remaining path was kept, regardless of
outcome.

1. Defer the 77 paths in the `blocked` tier. They need `bcmath.scale` or
   `filter.default` settings, `GET` or `POST` input, `zend_test`,
   OPcache or unsupported sections.
2. Defer all of `ext/random/tests/` (72 paths) and
   `ext/reflection/tests/` (133 paths). Most random cases depend on
   unseeded engines. The reflection set alone would nearly fill the
   160-test target and needs its own review. Both scopes remain open.
3. Review every section and dependency of the remaining 199 paths by
   hand and defer the 61 listed below.

Static tiers served only as hints. Names omit `.phpt`.

| Deferred | Reason | Files |
| ---: | --- | --- |
| 10 | Separate include fixture | `bcmath/bcround_*` (8), `json/json_validate_002`, `json/json_validate_004` |
| 13 | Opens the entry file as a resource | `ctype/ctype_*_variation1` (11), `json/json_encode_basic`, `json/unsupported_type_error` |
| 8 | Writes, reads or creates files, including temporary files | `hash/hash_file_basic`, `hash_file_basic1`, `hash_file_error`, `hash_hmac_file_basic`, `hash_update_file`, `hash_update_stream`, `hash_update_stream_basic_001`, `xxh3_invalid_options_large_input` |
| 6 | The SDK lacks the `mhash()` compatibility layer, so `SKIPIF` would skip | `hash/gh16711_1`, `gh16711_2`, `mhash_001` through `004` |
| 12 | Memory exhaustion or large allocations | `bcmath/gh17398`, `filter/oom_filter_var`, `oom_filter_var_array`, `oom_filter_var_full_special_chars`, `hash/hash_pbkdf2_large_length`, `hash_pbkdf2_max_length`, `hash_pbkdf2_max_length_raw`, `json/json_decode_oom_utf8_substitute`, `json_encode_oom_escape`, `json_encode_oom_hooked_property_recursion_guard`, `json_encode_oom_partial_output`, `json_encode_oom_pretty_print` |
| 2 | Stack limit setting with deep recursion | `filter/filter_recursive_stack_limit`, `json/gh15168` |
| 3 | Child `php-cgi` processes and generated scripts | `filter/oom_filter_default_encoded`, `oom_filter_input`, `oom_filter_input_array` |
| 4 | Locale, environment or server variables | `filter/bug44779`, `filter/bug52209`, `json/bug41403`, `json/bug42785` |
| 1 | Marked `XFAIL` | `filter/bug67167.02` |
| 1 | 32-bit only | `bcmath/number/construct_32bit` |
| 1 | Evaluates generated PHP source | `tokenizer/token_get_all_variation19` |

I read each of the 138 selected programs before freezing the
[manifest](php-8.4.29.sha256). Each file has `TEST`, `FILE` and one
`EXPECT` (97) or `EXPECTF` (41). Optional sections are `EXTENSIONS` (63),
`INI` (6), `SKIPIF` (4, each a 64-bit check that passes on arm64) and
`CREDITS` (1). No selected test needs external files, processes, network
access or randomness. Strings such as URLs, `fopen()` calls and `include`
statements appear only as data passed to validators or the tokenizer.
`xxhash_secret` uses a fixed secret; its `random_bytes()` call is
commented out.

The hash cases cover published vectors for every bundled algorithm,
HMAC, HKDF, PBKDF2, context copying, cloning and serialization, and seed
and secret options. The tokenizer cases cover `token_get_all()`,
`PhpToken` and `TOKEN_PARSE` on heredocs, attributes, namespaced names and
parse errors. The others cover filter validation of integers, URLs, IP
ranges and email, JSON parsing and depth limits, and four BCMath
memory-safety regressions. The [BCMath values](../bcmath-values/README.md)
shard deferred those four to this kind of isolated review.

## Reproduce offline

Run in Bash from the repository root on macOS with Python 3.9+, Git
supporting `--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute
paths for `PHP_SRC` (stable, trusted php-src checkout), `PHPC` (verified
compiler), `PHPC_EMBED_RUNTIME` (matching full SDK) and `PRIVATE` (private
directory outside the repository). Verify compiler provenance before
setting the revision. Review all sections again before changing any pins.
Keep raw reports private.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/core-extensions.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/core-extensions/php-8.4.29.sha256
report="${PRIVATE:?}/core-extensions.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
ad16afd6c40cc73fc4a59a1a1c6c987597c847f56a26eab34fe9c45a31c1da34  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
for file in compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/*/php-8.4.29}.sha256; do
  if [ "$file" != "$manifest" ]; then
    awk '{print $2}' "$file"
  fi
done > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 138
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
echo "Driver exit $rc"
shasum -a 256 -c "$scratch/inputs"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "compatibility/ci")
from compare import validate

report = json.loads(Path(sys.argv[2]).read_bytes())
rows = validate(report)
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
        or report["compiler_revision"] != os.environ["PHPC_COMPILER_REVISION"]
        or report["phpc_sha256"] != "437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437"
        or report["baseline"] != "sdk" or report["auto_extensions"]
        or set(report["modes"]) != {"run", "vm", "embedded"}
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print("Stock exits", Counter(row.get("stock_exit") for row in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Check the counts even on exit 0, which permits skips and unsupported cases.
Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.

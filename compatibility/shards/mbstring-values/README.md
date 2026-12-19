# PHP 8.4.29 additional mbstring tests

**143 of 147 tests matched stock in all three modes.** Stock PHP ran 146
tests, met every expectation and exited 0 each time. `phpc run` matched all
146. The relocatable VM and linked embedded program each matched 143 under
the [driver's path rules](../../README.md#reading-results). One test was
skipped by its own `SKIPIF`.

The driver exited 1 with three strict failures. No cases were unsupported,
timed out or counted as expectation-only matches. `pack_diagnostics`
recorded no MATCH or DIFFER.

| Outcome | Cases |
| --- | ---: |
| Strict pass in run, VM and embedded | 143 |
| Strict failure, pack rejected non-UTF-8 source | 3 |
| Skipped by `SKIPIF` | 1 |
| Total selected | 147 |

## Diagnostics

Three programs contain string literals in legacy encodings as raw bytes.
`phpc run` matched stock for each. Pack and the embedded link step both
exited 1 with empty stdout, so neither target executed. Stock PHP accepts
these bytes as ordinary string content. Names omit `.phpt`.

| Case | Literal bytes | Reported on stderr |
| --- | --- | --- |
| `bug26639` | Shift_JIS hiragana (`\x82\xa0`...) | `phpc: invalid utf-8 sequence of 1 bytes from index 12` |
| `mb_ereg_search_pos` | ISO-8859-1 text (`I\xf1t\xebrn`...) | `phpc: invalid utf-8 sequence of 1 bytes from index 53` |
| `mb_ereg_search_setpos` | ISO-8859-1 text (`I\xf1t\xebrn`...) | `phpc: invalid utf-8 sequence of 1 bytes from index 53` |

The pack rejection does not enter the driver's exit-255 diagnostic
comparison, so all three remain `FAIL`.

`mb_ereg_search_named_subpatterns_1` skipped with
`skip requires oniguruma < 6.9.4`. The SDK reports Oniguruma 6.9.10.
Its companion `mb_ereg_search_named_subpatterns_2` covers newer versions
and passed. No stock or candidate process ran for the skipped case.

## Frozen SDK result

The offline run on 2026-12-19 ran from 19:34:19 to 20:05:05 UTC on macOS
27.2.1 arm64, including time queued behind a shared two-slot limiter. The
checkout was `6b6dcc13d1df606c95799e6a21c18012e7198da3`. The
[driver](../../phpt.py) last changed in
`0c62e67bd6a7c419470f1b09fca24ec49dcf5d0f`. Compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` ran with the full
`phpc-8.4.29-darwin-aarch64-v2` SDK and PHP 8.4.29 NTS. The host also ran
other agents. The 1-minute load average was about 212 at the start and 58
at the end. The 30-second timeout was never reached.

Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The report's SDK fingerprint matched the
[Zend names run](../zend-names/README.md). The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons do
not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
The candidate pool is the 329 `mbstring-values` paths from the unmeasured
inventory in [#322](https://github.com/nWidart/phpc/pull/322) at `53a1c40`.
All are direct children of `ext/mbstring/tests/`. None is claimed by the
upstream, stdlib or shard manifests. Static tiers served only as hints.

Every pool file declares `EXTENSIONS`. I excluded 110 by section before
manual review.

| Sections | Count | Reason |
| --- | ---: | --- |
| `POST`, `POST_RAW` or `GET` | 8 | Request input that the driver does not supply |
| `CLEAN` with `sendmail_path` | 11 | Mail delivery through a fixture command |
| `INI` lowering `memory_limit` | 24 | Out-of-memory stress |
| `INI` with `zend.multibyte` | 16 | Script encoding outside the embedded runtime profile |
| Other `INI` | 51 | mbstring, encoding, output handler, stack and JIT settings outside the embedded runtime profile |

I read every section of the remaining 219 files and deferred 72 before
execution. The remaining 147 are frozen in inventory order in the
[manifest](php-8.4.29.sha256), below the 160-case cap.

| Reason | Count | Files |
| --- | ---: | --- |
| `SKIPIF` depends on the `SKIP_SLOW_TESTS` environment variable | 37 | All names ending in `_encoding` or `_encodings` with that check. All but `other_encodings` also include `encoding_tests.inc`, whose helpers read mapping files |
| Include or require other helpers | 16 | `gh10648`, `mb_http_output`, `mb_internal_encoding`, `mb_str_split_error_conditions`, `mb_str_split_other`, `mb_stripos`, `mb_stripos_invalid_offset`, `mb_strlen`, `mb_strpos`, `mb_strpos_invalid_offset`, `mb_strwidth`, `mb_substr`, `ucs2_encoding`, `ucs4_encoding`, `utf7imap_encoding`, `uuencode_encoding` |
| Open their own script | 2 | `mb_substitute_character_variation_strict_types`, `mb_substitute_character_variation_weak_types` |
| Size, stack or shutdown stress, as in [unicode-text](../unicode-text/README.md) | 5 | `bug76532`, `gh19397`, `gh20836`, `gh21223`, `mb_list_encodings_gc_uaf` |
| SAPI headers and output handlers | 10 | `mb_output_handler_euc_jp`, `mb_output_handler_pattern-{01,02,03,04,05,06,11,12}`, `mb_get_info_http_input` |
| Request input functions | 1 | `mb_http_input_errors` |
| Would reach mail delivery if a null-byte check failed | 1 | `mb_send_mail_null_bytes` |

Of the 147 selected files, 82 have a `SKIPIF`. Each skips only when an
mbstring function is missing, when Oniguruma is outside a version range or
on 32-bit platforms. 130 use `EXPECT` and 17 use `EXPECTF`. Four add
`CREDITS`. `mbregex_stack_limit2` also declares `iconv`. No selected
file has `INI`, `ENV`, `CLEAN` or request sections. No selected program
reads or writes files, opens sockets, sends mail or starts processes. All
dependencies are SDK built-ins.

A few programs change process state. `GHSA-74r9-qxhc-fx53`, `mb_chr_ord`,
`mbregex_stack_limit`, `mbregex_stack_limit2` and `retry_limit` call
`ini_set` for mbstring, encoding or regex limits. `gh21036` changes
`error_reporting`. `php_gr_jp_dev_884-1` calls `set_time_limit(2)`. Many
tests change the internal encoding, regex encoding, regex options or
substitute character. The largest loops are 80,000 `mb_chr` and `mb_ord`
round trips in `mb_chr_ord` and 30,000-byte subjects in
`mbregex_stack_limit`. `mb_ucfirst_lcfirst` builds 65,536-byte strings.

The cases cover mbregex matching, replacement, splitting and search state,
case mapping and folding, encoding conversion and detection, Base64,
quoted-printable, UTF-7, HTML entity and numeric entity handling, MIME
header encoding, kana conversion, mobile pictograms, ill-formed UTF
sequences, padding and trimming, and offset errors in the `mb_str*` search
functions.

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
scratch=$(mktemp -d /private/tmp/mbstring-values.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/mbstring-values/php-8.4.29.sha256
report="${PRIVATE:?}/mbstring-values.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
cddb69b9d524f4f88017e1c9f84d22627f5600ad6af63a44746ca1292b5d0994  $manifest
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
test "$#" -eq 147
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

Expect driver exit 1 with the counts above. Exit 0 would still permit
skips and unsupported cases, so check the counts. Exit 2 indicates a
selection, argument or preflight error.

# Upstream PHPT census

Verified coverage answers one question. For one compiler revision, binary and
SDK profile, how many tracked PHPTs in a PHP release have strict evidence of
agreement? Each path has equal weight within its release. The number cannot
estimate the fraction of language features supported or prove native execution.

## Verify the inventory

Use Python 3.9+ and Git with `--no-lazy-fetch` from the repository root.
Supply trusted local php-src repositories containing the tags and their objects.
These commands read Git objects and print metadata. They never check out files,
fetch missing objects, invoke PHP or run any PHPT section.

~~~sh
census=compatibility/census
for version in 8.4.29 8.3.38; do
    repo="$HOME/Sites/php/php-src-$version"
    python3 -B "$census/inventory.py" "$version" "$repo" |
        cmp - "$census/php-$version.shards" || exit 1
done
~~~

| Release and manifest | Zend | tests | ext | sapi | All paths | Shards |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [8.4.29](php-8.4.29.shards) | 5,086 | 872 | 15,372 | 390 | 21,720 | 136 |
| [8.3.38](php-8.3.38.shards) | 4,397 | 869 | 14,116 | 363 | 19,745 | 131 |

The first line pins the tag, peeled commit and path count. The indexer walks
the complete tree, checks each regular `.phpt` object's Git ID against its
bytes and hashes the raw content with SHA-256. Identical blobs at different
paths count separately. Dirty files and untracked files have no effect.

Each remaining line records the SHA-256, path count and name of one shard.
Suites are `Zend`, `tests`, each `ext/<extension>` and each `sapi/<interface>`.
Within each suite, sort paths lexicographically and take consecutive groups of
up to 256. The digest covers every line of the expanded manifest in order
(lowercase SHA-256, two spaces, exact relative path, LF, encoded as UTF-8).
This freezes every path and digest without storing upstream source. Both
tools check the complete frozen manifest before producing results.

~~~sh
repo="$HOME/Sites/php/php-src-8.4.29"
python3 -B "$census/inventory.py" 8.4.29 "$repo" --shard sapi/cli/001
python3 -B "$census/inventory.py" 8.4.29 "$repo" --shard all | wc -l
~~~

Shard membership grants no permission to run tests. PHPTs can execute arbitrary
code, including in setup and cleanup. Review each program and its dependencies
before any separate measurement.

## Import existing private reports

The only profile here is `sdk-full`. Use raw JSON from the reviewed
[90-case selection](../upstream/README.md) for 8.4.29 and/or the
[64-case selection](../stdlib/README.md#compare-runtime-baselines) for the
matching release. Both must use the SDK CLI baseline, full v2 registry,
relocatable VM and linked embedded execution. Keep raw reports, provenance
and diagnostics outside the checkout. The public JSON projection omits
evidence required by this importer.

Set `private` to the private report directory and `revision` to the **full
commit used to build the tested phpc binary**. For reports with that
`compiler_revision`, run the following command. Omit a `--report` pair to
account for a single selection.

~~~sh
umask 077
python3 -B "$census/evidence.py" 8.4.29 "$repo" --profile sdk-full \
    --revision "$revision" \
    --report upstream "$private/upstream.json" \
    --report stdlib "$private/stdlib.json"
~~~

### Reports with a null compiler revision

A null value needs independent build evidence. Never infer the revision from
the current checkout, a similar source tree or the report date. If you cannot
verify the binary against a clean build or a trusted build record, leave the
cases unmeasured. Preserve the original reports byte for byte.

For a verified build, set `compiler` to the exact binary and `source` to a
description of the build record tying it to `revision`. This example creates
a private sidecar for both reports and refuses to overwrite an existing one.

~~~sh
python3 - "$private" "$revision" "$compiler" "$source" <<'PY'
import hashlib, json, sys
from pathlib import Path

directory, revision, compiler, source = sys.argv[1:]
root = Path(directory)
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

record = dict(compiler_revision=revision, phpc_sha256=digest(Path(compiler)),
              source=source, reports={name: digest(root / (name + ".json"))
                                      for name in ("upstream", "stdlib")})
with (root / "provenance.json").open("x") as stream:
    json.dump(record, stream, indent=2)
PY
python3 -B "$census/evidence.py" 8.4.29 "$repo" --profile sdk-full \
    --revision "$revision" --provenance "$private/provenance.json" \
    --report upstream "$private/upstream.json" \
    --report stdlib "$private/stdlib.json"
~~~

The sidecar binds the exact report set, raw file hashes, binary digest and
revision. It cannot override a recorded revision. The summary marks external
provenance. Build attribution and the authenticity of the original driver
reports remain the operator's responsibility.

## Read the counts

[Driver validation](../ci/compare.py) checks status, mode totals, verdicts,
stock exits and runtime fingerprints. The importer additionally requires
complete reviewed selections with matching release paths and hashes. The
90-case wrapper uses one or two workers and a 30-second timeout. The 64-case
wrapper uses one worker and 45 seconds. Each must match its own policy. All
reports must share the same compiler digest, revision and complete SDK
fingerprint, including the stock runtime. The eight paths shared by the two
selections count once. Conflicting rows, missing identities, duplicate JSON
keys and incomplete comparisons invalidate the import. Exit 2 means invalid
input. Exit 0 means the accounting succeeded, even when comparisons failed.

| Count | Evidence |
| --- | --- |
| `pass` | Stock satisfied the PHPT expectation. Run, VM execution and the linked program all matched its exit, stdout and stderr under the [driver's path rules](../README.md#reading-results). Matching nonzero exits qualify. |
| `comparison_failure` | Completed comparisons differ in exit status or output beyond the expectation-only case. |
| `matching_rejection` | VM packing reproduced the stock diagnostic. No VM program executed. |
| `expectation_only` | Every differing mode still satisfied the PHPT expectation. Strict output differed. |
| `skip`, `unsupported` | The driver skipped the case or could not support its requirements. |
| `harness_error` | Stock verification failed, a process failed, or the report cannot establish a completed comparison, including other pack or link failures. |
| `unmeasured` | No imported row for this release path. |

**Verified coverage** divides passes by all tracked release paths, including
every other bucket. **Tested agreement** divides the same passes by passes
plus comparison failures and expectation-only cases. A zero tested denominator
gives a null percentage. Never add percentages across releases or profiles.

A successful pack alone earns no credit. The importer relies on the
[driver](../phpt.py) recording VM PASS only after `exec` returns and matches
stock. It uses driver diagnostics conservatively to distinguish comparison
failures from harness errors. Other modes, reviewed negative contracts
and CI publication remain future work.

## Register a reviewed selection

The census reads reports offline. It never searches for new manifests or
executes tests. A shard in the release inventory is a unit of indexing.
A selection is a set of reviewed tests that may span several inventory shards.

1. Reserve new PHP 8.4.29 paths under one upstream directory. Review each
   complete PHPT and its prerequisites. Use only self-contained cases covered
   by the current driver schema. External fixtures and XFAIL need separate
   support. Save the SHA-256 manifest under
   `compatibility/shards/<name>/php-8.4.29.sha256`, with one lowercase digest,
   two spaces and the exact release path per line. Use UTF-8 and LF.
2. Independently compare every pin with the full inventory above. Review
   the selection and its driver settings before adding the name to
   `SELECTIONS` in [evidence.py](evidence.py). Use a `Selection` containing
   the repository manifest path, exact case count, timeout in seconds,
   permitted worker counts, SHA-256 of the entire manifest file and upstream
   directory prefix ending in `/`. Compute the digest with
   `shasum -a 256 "$manifest"`. Never derive this policy from the report.
3. Run the tests below. Import with an extra `--report NAME FILE` pair.
   Include every submitted report in the provenance sidecar when required.
   A changed manifest needs a fresh review. The only cross-release selection
   is the original standard library set.

When importing a new selection, the census checks all registered manifests
against the release, even those without a submitted report. Only the eight
paths shared by the two original manifests may overlap. Only submitted rows
can earn credit. Omitted paths stay unmeasured and the denominator stays
fixed. The CLI lists admitted names in `--help`.

Run the synthetic tests without php-src or PHP.

~~~sh
python3 -B -m unittest discover -s compatibility/census -v
~~~

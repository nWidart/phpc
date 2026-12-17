"""Diagnostic stage timings from temporary copies of the streaming checkout."""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import batch

COUNT = 10_000
ROUNDS = 6


def instrument(source, *, fused=False):
    # Keep timers out of the production CLI and the end-to-end benchmark.
    def replace(marker, code):
        nonlocal source
        if source.count(marker) != 1:
            raise ValueError(f"checkout source changed near {marker!r}")
        source = source.replace(marker, code)

    if fused:
        # Keep the entire function prefix intact for native compilation.
        init = "$priceOrder = 0;"
        stages = "compact('priceOrder')"
        call = "            $response = ['total_cents' => priceOrder($record)];"
        replace(call, """            $beforeOrder = hrtime(true);
            $total = priceOrder($record);
            $priceOrder += hrtime(true) - $beforeOrder;
            $response = ['total_cents' => $total];""")
    else:
        init = """global $decode, $validate, $price;
    $decode = $validate = $price = 0;"""
        stages = "compact('decode', 'validate', 'price')"
        replace("    $order = json_decode", """    global $decode, $validate, $price;
    $start = hrtime(true);
    $order = json_decode""")
        replace("    if (!is_array($order", """    $decoded = hrtime(true);
    if (!is_array($order""")
        replace("    return checkout($order->items, $discount);", """    $validated = hrtime(true);
    $total = checkout($order->items, $discount);
    $priced = hrtime(true);
    $decode += $decoded - $start;
    $validate += $validated - $decoded;
    $price += $priced - $validated;
    return $total;""")
    replace("    $line = 0;", f"""    {init}
    $inputNs = $outputNs = 0;
    $start = hrtime(true);
    $line = 0;""")
    replace("    while (($record = fgets(STDIN, MAX_RECORD_BYTES + 3)) !== false) {",
            """    while (true) {
        $beforeInput = hrtime(true);
        $record = fgets(STDIN, MAX_RECORD_BYTES + 3);
        $inputNs += hrtime(true) - $beforeInput;
        if ($record === false) break;""")
    replace("    $output = json_encode", """    $beforeOutput = hrtime(true);
        $output = json_encode""")
    replace("    }\n    if (!feof(STDIN))", """        $outputNs += hrtime(true) - $beforeOutput;
    }
    $elapsed = hrtime(true) - $start;
    if (!feof(STDIN))""")
    replace("    return $status;", f"""    $stages = {stages};
    $other = $elapsed - array_sum($stages) - $inputNs - $outputNs;
    file_put_contents(getenv('CHECKOUT_STATS'), json_encode($stages + [
        'orders' => $line, 'elapsed' => $elapsed, 'input' => $inputNs, 'output' => $outputNs, 'other' => $other
    ], JSON_THROW_ON_ERROR));
    return $status;""")
    return source


def profile(tmp, input_mode="pipe"):
    source = tmp / "instrumented.php"
    fused = tmp / "fused.php"
    original = batch.EXAMPLE.read_text()
    source.write_text(instrument(original))
    fused.write_text(instrument(original, fused=True))
    payload, expected, _ = batch.fixture(COUNT)
    payload = batch.stage_input(input_mode, tmp / "orders.ndjson", payload)
    report = dict(orders=COUNT, rounds=ROUNDS, input=input_mode, load_before=os.getloadavg(),
                  modes={}, failed=False, preflight_errors={})
    commands = batch.prepare(tmp, report, source, fused)
    stats = tmp / "stats.json"
    env = dict(os.environ, CHECKOUT_STATS=str(stats))
    env.pop("PHPC_TRACE", None)

    def sample(name, trace=None):
        stats.unlink(missing_ok=True)
        batch.launch(commands[name], env, payload, expected, trace)
        values = json.loads(stats.read_text())
        stages = {"priceOrder"} if name.endswith("_native") else {"decode", "validate", "price"}
        if (not isinstance(values, dict) or values.pop("orders", None) != COUNT
                or values.keys() != stages | {"elapsed", "input", "output", "other"}
                or any(type(t) is not int or t < 0 for t in values.values())):
            raise ValueError(f"invalid timings for {name}")
        return values

    rows = report["samples_ns"] = {}
    for name in commands:
        try:
            sample(name, batch.trace_for(name, COUNT))
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            report["preflight_errors"][name] = str(error)
            report["failed"] = True
            continue
        rows[name] = []
    for i in range(ROUNDS):
        for name in (rows if i % 2 == 0 else reversed(rows)):
            rows[name].append(sample(name))
    report["median_ms"] = {
        name: {key: statistics.median(row[key] for row in samples) / 1e6 for key in samples[0]}
        for name, samples in rows.items()
    }
    report["load_after"] = os.getloadavg()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", choices=["pipe", "file"], default="pipe",
                        help="feed stdin via pipe (default) or a prewritten file")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = profile(Path(tmp), args.input)
    print(json.dumps(result, indent=2))
    sys.exit(int(result["failed"]))

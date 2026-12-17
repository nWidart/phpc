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


def instrument(source, variant):
    # Keep timers out of the production CLI and the end-to-end benchmark.
    def replace(marker, code):
        nonlocal source
        if source.count(marker) != 1:
            raise ValueError(f"checkout source changed near {marker!r}")
        source = source.replace(marker, code)

    if variant == "native":
        replace("            $output = orderResponse($record);", """            $before = hrtime(true);
            $output = orderResponse($record);
            $responseNs += hrtime(true) - $before;""")
    else:
        replace(r"""    return json_encode(['total_cents' => priceOrder($json)], JSON_THROW_ON_ERROR) . "\n";""",
                r"""    global $encodeNs;
    $total = priceOrder($json);
    $beforeEncode = hrtime(true);
    $output = json_encode(['total_cents' => $total], JSON_THROW_ON_ERROR) . "\n";
    $encodeNs += hrtime(true) - $beforeEncode;
    return $output;""")
    if variant == "decoder":
        replace("    $total = priceOrder($json);", """    global $priceOrderNs;
    $beforeOrder = hrtime(true);
    $total = priceOrder($json);
    $priceOrderNs += hrtime(true) - $beforeOrder;""")
    elif variant == "pricing":
        replace("    $order = json_decode", """    global $decodeNs, $validateNs, $priceNs;
    $start = hrtime(true);
    $order = json_decode""")
        replace("    if (!is_array($order", """    $decoded = hrtime(true);
    if (!is_array($order""")
        replace("    return checkout($order->items, $discount);", """    $validated = hrtime(true);
    $total = checkout($order->items, $discount);
    $priced = hrtime(true);
    $decodeNs += $decoded - $start;
    $validateNs += $validated - $decoded;
    $priceNs += $priced - $validated;
    return $total;""")
    names = STAGES[variant] + ["input", "write"]
    timers = ", ".join("$" + name + "Ns" for name in names)
    stages = ", ".join(f"'{name}' => $" + name + "Ns" for name in names)
    replace("    $line = 0;", f"""    global {timers}, $writes;
    $writes = {timers.replace(', ', ' = ')} = 0;
    $start = hrtime(true);
    $line = 0;""")
    replace("    while (($record = fgets(STDIN, MAX_RECORD_BYTES + 3)) !== false) {",
            """    while (true) {
        $beforeInput = hrtime(true);
        $record = fgets(STDIN, MAX_RECORD_BYTES + 3);
        $inputNs += hrtime(true) - $beforeInput;
        if ($record === false) break;""")
    replace("        $written = @fwrite(STDOUT, $bytes);", """        global $writes, $writeNs;
        ++$writes;
        $beforeWrite = hrtime(true);
        $written = @fwrite(STDOUT, $bytes);
        $writeNs += hrtime(true) - $beforeWrite;""")
    replace("    return $status;", f"""    $elapsed = hrtime(true) - $start;
    $stages = [{stages}];
    file_put_contents(getenv('CHECKOUT_STATS'), json_encode($stages + [
        'orders' => $line, 'writes' => $writes, 'elapsed' => $elapsed,
        'other' => $elapsed - array_sum($stages)
    ], JSON_THROW_ON_ERROR));
    return $status;""")
    return source


STAGES = {"pricing": ["decode", "validate", "price", "encode"],
          "decoder": ["priceOrder", "encode"], "native": ["response"]}


def profile(tmp, input_mode="pipe", buffered=False):
    original = batch.EXAMPLE.read_text()
    scripts = {}
    for variant in STAGES:
        path = tmp / f"timed-{variant}.php"
        path.write_text(instrument(original, variant))
        scripts[variant] = path

    payload, expected, _ = batch.fixture(COUNT)
    payload = batch.stage_input(input_mode, tmp / "orders.ndjson", payload)
    report = dict(orders=COUNT, rounds=ROUNDS, input=input_mode, buffered=buffered,
                  load_before=os.getloadavg(),
                  modes={}, failed=False, preflight_errors={})
    commands = batch.prepare(tmp, report, scripts["pricing"], scripts["decoder"], scripts["native"])
    if buffered:
        for cmd in commands.values():
            cmd.append("--buffered")
    stats = tmp / "stats.json"
    env = dict(os.environ, CHECKOUT_STATS=str(stats))
    env.pop("PHPC_TRACE", None)

    def sample(name, trace=None):
        stats.unlink(missing_ok=True)
        batch.launch(commands[name], env, payload, expected, trace)
        values = json.loads(stats.read_text())
        variant = name.rsplit("_", 1)[-1]
        stages = set(STAGES["pricing" if variant == "stock" else variant])
        if (not isinstance(values, dict) or values.pop("orders", None) != COUNT
                or values.keys() != stages | {"elapsed", "input", "write", "writes", "other"}
                or any(type(t) is not int or t < 0 for t in values.values())):
            raise ValueError(f"invalid timings for {name}")
        count = values.pop("writes")
        if not (0 < count < COUNT if buffered else count == COUNT):
            raise ValueError(f"unexpected fwrite count for {name}: {count}")
        return values, count

    writes = report["write_calls"] = {}
    rows = report["samples_ns"] = {}
    for name in commands:
        try:
            sample(name, batch.trace_for(name, COUNT))
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            report["preflight_errors"][name] = str(error)
            report["failed"] = True
            continue
        rows[name] = []
        writes[name] = []
    for i in range(ROUNDS):
        for name in (rows if i % 2 == 0 else reversed(rows)):
            values, count = sample(name)
            rows[name].append(values)
            writes[name].append(count)
    report["median_ms"] = {
        name: {key: statistics.median(row[key] for row in samples) / 1e6 for key in samples[0]}
        for name, samples in rows.items()
    }
    report["load_after"] = os.getloadavg()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    batch.input_argument(parser)
    parser.add_argument("--buffered", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = profile(Path(tmp), args.input, args.buffered)
    print(json.dumps(result, indent=2))
    sys.exit(int(result["failed"]))

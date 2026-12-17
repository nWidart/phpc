"""Diagnostic stage timings from a temporary copy of the streaming checkout."""
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile

sys.dont_write_bytecode = True
import batch

COUNT = 10_000
ROUNDS = 6


def instrument(source):
    # Keep timers out of the production CLI and the end-to-end benchmark.
    def replace(marker, code):
        nonlocal source
        if source.count(marker) != 1:
            raise ValueError(f"checkout source changed near {marker!r}")
        source = source.replace(marker, code)

    replace("    $order = json_decode", """
    global $decode, $validate, $price;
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
    replace("    $line = 0;", """    global $decode, $validate, $price;
    $decode = $validate = $price = $outputNs = 0;
    $start = hrtime(true);
    $line = 0;""")
    replace("    $output = json_encode", """    $beforeOutput = hrtime(true);
        $output = json_encode""")
    replace("    }\n    if (!feof(STDIN))", """        $outputNs += hrtime(true) - $beforeOutput;
    }
    $elapsed = hrtime(true) - $start;
    if (!feof(STDIN))""")
    replace("    return $status;", """    $other = $elapsed - $decode - $validate - $price - $outputNs;
    file_put_contents(getenv('CHECKOUT_STATS'), json_encode([
        'orders' => $line, 'elapsed' => $elapsed, 'decode' => $decode,
        'validate' => $validate, 'price' => $price, 'output' => $outputNs, 'other' => $other
    ], JSON_THROW_ON_ERROR));
    return $status;""")
    return source


def profile(tmp):
    source = tmp / "instrumented.php"
    source.write_text(instrument(batch.EXAMPLE.read_text()))
    payload, expected, _ = batch.fixture(COUNT)
    report = dict(orders=COUNT, rounds=ROUNDS, load_before=os.getloadavg(), modes={}, failed=False)
    commands = batch.prepare(tmp, report, source)
    stats = tmp / "stats.json"
    env = dict(os.environ, CHECKOUT_STATS=str(stats))
    env.pop("PHPC_TRACE", None)
    rows = report["samples_ns"] = {name: [] for name in commands}
    for name, cmd in commands.items():
        trace = b"" if name.endswith("_stock") else batch.TRACE.encode() * COUNT
        batch.launch(cmd, env, payload, expected, trace)
    for i in range(ROUNDS):
        for name in (commands if i % 2 == 0 else reversed(commands)):
            stats.unlink(missing_ok=True)
            batch.launch(commands[name], env, payload, expected)
            values = json.loads(stats.read_text())
            if values.pop("orders") != COUNT or min(values.values()) < 0:
                raise ValueError(f"invalid timings for {name}")
            rows[name].append(values)
    report["median_ms"] = {
        name: {key: statistics.median(row[key] for row in samples) / 1e6 for key in samples[0]}
        for name, samples in rows.items()
    }
    report["load_after"] = os.getloadavg()
    return report


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        result = profile(Path(tmp))
    print(json.dumps(result, indent=2))
    sys.exit(int(result["failed"]))

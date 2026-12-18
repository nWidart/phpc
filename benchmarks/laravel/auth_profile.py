"""Profile request stages and request rebinding in disposable copies of reusable builds."""
import argparse
import collections
import json
from pathlib import Path
import shutil
import statistics
import sys
import tempfile

sys.dont_write_bytecode = True
from auth import scenario, worker


def patch(path, edits):
    code = path.read_text()
    for before, after in edits:
        if code.count(before) != 1:
            raise ValueError(f"unrecognized instrumentation site in {path.name}")
        code = code.replace(before, after)
    path.write_text(code)


def instrument(app, clear_sessions):
    entry = app / "auth.php"
    shutil.copyfile(Path(__file__).with_name("auth.php"), entry)
    patch(entry, [
        ("$router = $app['router'];", r"""
        $seen = 0;
        $sessionCount = function ($discard) {
            $count = count($this->storage);
            if ($discard) $this->storage = [];
            return $count;
        };
        $router = $app['router'];"""),
        ("$request = readRequest($line);", """
        $GLOBALS['rebindNs'] = $GLOBALS['rebinds'] = $GLOBALS['callbacks'] = $GLOBALS['maxCallbacks'] = 0;
        $t0 = hrtime(true);
        $request = readRequest($line);
        $t1 = hrtime(true);"""),
        ("$kernel->terminate($request, $response);", """
        $t2 = hrtime(true);
        $kernel->terminate($request, $response);
        $t3 = hrtime(true);"""),
        ("Facade::clearResolvedInstances();", "Facade::clearResolvedInstances(); $t4 = hrtime(true);"),
        ("while ($bytes !== '') {", "$t5 = hrtime(true); while ($bytes !== '') {"),
        ("$bytes = substr($bytes, $n);\n        }", """$bytes = substr($bytes, $n);
        }
        $t6 = hrtime(true);
        $used = memory_get_usage();
        $handler = $request->session()->getHandler();
        if ($handler::class !== \\Illuminate\\Session\\ArraySessionHandler::class) throw new LogicException();
        $stored = $sessionCount->call($handler, (++$seen % 18 === 0) && CLEAR_TEST_SESSIONS);
        file_put_contents(__DIR__.'/timing.jsonl', json_encode([
            'case' => $request->path().'/'.$status, 'read_ns' => $t1-$t0,
            'handle_ns' => $t2-$t1, 'terminate_ns' => $t3-$t2,
            'reset_ns' => $t4-$t3, 'serialize_ns' => $t5-$t4,
            'write_ns' => $t6-$t5, 'total_ns' => $t6-$t0,
            'rebind_ns' => $GLOBALS['rebindNs'], 'callbacks' => $GLOBALS['callbacks'],
            'max_callbacks' => $GLOBALS['maxCallbacks'],
            'rebinds' => $GLOBALS['rebinds'], 'php_bytes' => $used, 'sessions' => $stored,
        ], JSON_THROW_ON_ERROR)."\\n", FILE_APPEND);""".replace("CLEAR_TEST_SESSIONS", "true" if clear_sessions else "false")),
    ])
    container = app / "vendor/laravel/framework/src/Illuminate/Container/Container.php"
    patch(container, [
        ("""foreach ($callbacks as $callback) {
            $callback($this, $instance);
        }""", """$start = hrtime(true);
        foreach ($callbacks as $callback) {
            $callback($this, $instance);
        }
        if ($abstract === 'request' && isset($GLOBALS['rebinds'])) {
            $GLOBALS['rebindNs'] += hrtime(true) - $start;
            ++$GLOBALS['rebinds'];
            $GLOBALS['callbacks'] = count($callbacks);
            $GLOBALS['maxCallbacks'] = max($GLOBALS['callbacks'], $GLOBALS['maxCallbacks']);
        }"""),
    ])


def summary(rows):
    fields = [k for k in rows[0] if k.endswith("_ns")]
    return {k: statistics.median(r[k] for r in rows) for k in fields}


def profile(build, cycles, clear_sessions):
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "app"
        shutil.copytree(build / "app", app)
        instrument(app, clear_sessions)
        command = [shutil.which("php"), "-n", "-d", f"extension={build.resolve()}/native.so",
                   app / "auth.php"]
        with worker(build.name, command) as client:
            for _ in range(cycles + 1):
                scenario(client)
        rows = [json.loads(line) for line in (app / "timing.jsonl").read_text().splitlines()]
    if len(rows) != (cycles + 1) * 18 or not all(r["rebinds"] for r in rows):
        raise ValueError("incomplete profile")
    rows = rows[18:]
    by_case = collections.defaultdict(list)
    for row in rows:
        by_case[row["case"]].append(row)
    width = 18 * min(10, cycles // 2)
    return dict(build=str(build), requests=len(rows),
                first=summary(rows[:width]), last=summary(rows[-width:]),
                callbacks=[rows[0]["callbacks"], rows[-1]["callbacks"]],
                rebinds=sorted(set(r["rebinds"] for r in rows)),
                clear_sessions=clear_sessions, sessions=[rows[0]["sessions"], rows[-1]["sessions"]],
                max_callbacks=max(r["max_callbacks"] for r in rows),
                php_bytes=[rows[0]["php_bytes"], rows[-1]["php_bytes"]],
                by_case={k: summary(v) for k, v in by_case.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, nargs="+")
    parser.add_argument("--cycles", type=int, default=200)
    parser.add_argument("--clear-sessions", action="store_true",
                        help="diagnostic only: empty the private array store after each complete 18-request scenario")
    args = parser.parse_args()
    if not 2 <= args.cycles <= 1000:
        parser.error("use 2 to 1000 cycles")
    print(json.dumps([profile(build, args.cycles, args.clear_sessions) for build in args.build]))

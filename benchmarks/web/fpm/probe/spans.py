"""Decode the serial worker probe and validate saved diagnostic windows."""
import struct

if not __debug__:
    raise SystemExit("unset PYTHONOPTIMIZE")

SCHEMA = 2
ROW = struct.Struct("=12Q")
HOOKS = {1: "uncompress", 2: "inflate"}


def phases(row):
    # The worker may send END before the supervisor processes the response head.
    tx, decoded, reply, headers, done, end, load, inflate, calls, inflates = row[:10]
    assert 0 < tx <= decoded <= reply <= headers <= end
    assert reply <= done <= end and 0 <= inflate <= load <= done - decoded
    return dict(request=decoded - tx, headers=headers - reply, completion=end - done,
                loader=load, inflate=inflate, remainder=load - inflate)


def validate(record, route, raw, schema):
    assert schema in (1, SCHEMA) and len(record) == (10 if schema == 1 else 12)
    phases(record)
    modules = 1 + (route == "quote")
    compressed = 0 if raw else modules
    assert tuple(record[8:10]) == (modules, compressed)
    assert record[6] > 0 and (record[7] == 0 if raw else record[7] > 0)
    if schema == SCHEMA:
        chunks, hook = record[10:]
        assert hook in HOOKS, "missing or incomplete decompression hook"
        assert chunks == (2 * compressed if hook == 2 else 0), "unexpected inflate call count"
        return HOOKS[hook]
    return "uncompress"


def validate_window(records, row, schema):
    (_, samples, _), = row["results"]
    raw = row["server"].endswith("-raw")
    hooks = set()
    for record, (route, _, _, start, elapsed) in zip(records, samples, strict=True):
        hooks.add(validate(record, route, raw, schema))
        assert start <= record[0] <= record[5] <= start + elapsed
    assert len(hooks) == 1, "missing or mixed loader hooks in request window"
    return hooks.pop()


def decode(data, row, mix):
    assert len(data) == 8192 * ROW.size, "unexpected probe mapping size"
    header, *records = ROW.iter_unpack(data)
    assert header == (SCHEMA,) + (0,) * 11, "missing probe schema"
    # Login and five warm cycles precede the samples. A final cart check follows.
    warmup = ("login",) + mix * 5
    stop = len(warmup) + len(row["results"][0][1])
    assert stop < len(records) and not any(map(any, records[stop + 1:]))
    samples = records[len(warmup):stop]
    hook = validate_window(samples, row, SCHEMA)
    raw = row["server"].endswith("-raw")
    for record, route in zip(records[:len(warmup)] + [records[stop]], (*warmup, "cart"), strict=True):
        assert validate(record, route, raw, SCHEMA) == hook
    return samples

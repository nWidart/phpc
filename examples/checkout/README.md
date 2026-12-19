# Checkout CLI

From the repository root, send one JSON order to a 64-bit PHP CLI.

~~~sh
php -n examples/checkout/checkout.php < examples/checkout/order.json
~~~

The [sample order](order.json) contains two lines and a 10% order discount.

~~~json
{
  "items": [
    {"unit_cents": 1299, "quantity": 2},
    {"unit_cents": 249, "quantity": 12}
  ],
  "discount_percent": 10
}
~~~

Expected stdout is one JSON line.

~~~json
{"total_cents":5359}
~~~

1. Each line of 10 or more units earns 10% off that line. The second line
   costs 2,988 cents less 298, bringing the two-line subtotal to 5,288.
2. Apply the order discount to that subtotal. Both discounts round down to
   whole cents. Subtracting 528 leaves 4,760.
3. Add 599 cents for shipping if the discounted subtotal is below 5,000.
   Shipping is free at exactly 5,000.

The caller supplies prices and any approved discount. The application checks that
`items` is an array of 1–1,000 objects, each with integer `unit_cents`
(1–1,000,000) and `quantity` (1–1,000). The optional integer
`discount_percent` (0–50) defaults to zero. These limits keep intermediate
products in range. Invalid input produces an error on stderr, no stdout
and exit code 1.

## Batch mode

Use `--batch` to process newline-delimited JSON on stdin. The [example stream](orders.ndjson) has three independent orders. Omit the flag for a single JSON document that can span multiple lines.

~~~sh
php -n examples/checkout/checkout.php --batch < examples/checkout/orders.ndjson
target/release/phpc run examples/checkout/checkout.php --batch < examples/checkout/orders.ndjson
~~~

Both print the same three totals.

~~~jsonl
{"total_cents":5359}
{"total_cents":5000}
{"total_cents":5598}
~~~

- Each LF or CRLF ends a record. The final record can end at EOF. Empty input is valid and produces no output. Blank lines count as invalid records.
- Send one compact order per line, up to 1,048,576 bytes excluding the line ending. The reader drains the rest of an oversized record in bounded chunks and resumes at the next line.
- Each physical line gets one JSON response on stdout, in input order. By default the CLI writes it immediately. For example, a malformed second record yields `{"line":2,"error":"Syntax error"}`. Later records are still processed. A missing discount uses zero for that order.
- Exit status is 0 for an entirely valid stream, 1 if any order failed and 2 for usage or detected stream errors. On status 1 keep the successful results. Traces and stream diagnostics go to stderr.

Batch mode requests 64 KiB reads from the PHP stream. A complete line is processed immediately, even when the writer keeps stdin open. Records can span reads. When sending many orders together, use file redirection or write several orders at once to reduce pipe overhead. Flush after a line when the sender needs its response before sending more.

### Buffered output

For offline jobs, use the same input protocol with an additional flag.

~~~sh
target/release/phpc run examples/checkout/checkout.php --batch --buffered < examples/checkout/orders.ndjson
~~~

This groups complete response lines, including errors, into one write once their combined size reaches 65,536 bytes. The last line may take a block slightly over that threshold. EOF flushes the tail. A short write retries only the unwritten suffix. A failed or zero-byte write reports a diagnostic on stderr and exits 2, even after an invalid order.

**Keep the default `--batch` for interactive callers.** With `--buffered`, a sender that waits for each reply before sending more data can wait indefinitely. The buffer has no timeout.

All modes call the same PHP function for each record. The CLI never collects the batch. The [batch benchmark](../../benchmarks/checkout/batch.md) includes input, validation, pricing, output and startup.

## Native dispatch

~~~sh
cargo build --release --locked
target/release/phpc inspect examples/checkout/checkout.php
PHPC_TRACE=1 target/release/phpc run examples/checkout/checkout.php < examples/checkout/order.json
~~~

Expect `inspect` to list `lineTotal`, `checkout`, `priceOrder` and `orderResponse`. The sample prints just `phpc_native_3 native` on stderr. The generated helper checks the bytes, stores two integers per item in a private buffer and runs the same checked pricing loop used by `checkout`, including the inlined `lineTotal`. The response helper formats the resulting signed integer directly into a JSON line. Zend handles framing, error encoding and output.

The compiler currently recognizes the exact sequence in [checkout.php](checkout.php) in the global namespace.

1. Decode a string with `json_decode($json, false, 16, JSON_THROW_ON_ERROR)`. Require an array property with an explicit minimum and maximum length between 1 and 1,000.
2. Use `property_exists` to select an optional integer or a literal default. Require an integer and check inclusive bounds.
3. For each indexed row, read two distinct properties with `?? null`, then check each integer and its bounds. The guards throw `InvalidArgumentException`. All limits and the default must be nonnegative decimal integers.
4. Return a call to a previously compiled function taking the array and option. Its loop may only read validated properties. Changing a guard, adding side effects or calling a different kind of consumer can leave the entire decoder in PHP. Eligible pricing functions still compile independently.

The response wrapper returns exactly `json_encode(['total_cents' => priceOrder($json)], JSON_THROW_ON_ERROR) . "\n"`. The key can be any single-quoted ASCII identifier. The compiler checks the call to an earlier recognized decoder. Other flags, extra fields in the response, nonliteral keys or a different suffix leave encoding in PHP. Disabling or replacing `json_encode` returns control to PHP before pricing starts.

The helper accepts JSON whitespace, any property order and up to 1,048,578 bytes including line endings. Unused properties are allowed on orders and items. For example, this order still takes one native call and returns 5,000 cents.

~~~json
{"items":[{"sku":"A1","quantity":1,"unit_cents":5000}],"delivery":{"gift":true,"tags":["fragile"]}}
~~~

The reader validates ignored values without creating PHP objects. Keys and values may contain UTF-8 and JSON escapes. Nested arrays and objects count toward the decoder's depth limit of 16, which permits 15 open containers. Repeated unused names are harmless because nothing reads their values.

The last occurrence of a decoded name wins. This applies to the complete item list, the discount and each field within a row. The following order returns 5,000 cents with one `phpc_native_3 native` trace. The second list replaces the first and the final quantity replaces the string.

~~~json
{"items":[{}],"\u0069tems":[{"unit_cents":5000,"quantity":"old","quantity":1}]}
~~~

Each value must still be valid JSON at its original depth. A bad escape, invalid UTF-8 or a leading `\u0000` in a property name makes even an overwritten value fail. A NUL later in a name is legal and does not shorten it.

If the final quantity is a string instead, the original PHP code reports a validation error. With `PHPC_TRACE=1` the trace is

~~~text
phpc_native_3 fallback
phpc_native_2 replay
~~~

The response helper declined the order. The decoder recognized its caller and skipped the repeated native attempt. PHP ran the original decoder and guards. If those succeed, PHP can still call native pricing. A direct call to `priceOrder` still tries native decoding and reports `phpc_native_2 native` or `phpc_native_2 fallback`. The same applies if a replacement encoder caused the response helper to decline before decoding.

Longer single documents, disabled built-ins, pending interrupts and arithmetic failures also cause fallback. An oversized batch line is rejected by the CLI before dispatch.

See the [warm checkout benchmark](../../benchmarks/checkout/README.md) for pricing on already decoded carts.

## Run as one macOS executable

Build with a fresh output filename on a supported Mac.

~~~sh
target/release/phpc standalone examples/checkout/checkout.php target/my-checkout
PHPC_TRACE=1 ./target/my-checkout < examples/checkout/order.json
./target/my-checkout --batch < examples/checkout/orders.ndjson
~~~

The executable reads JSON on stdin and includes the runtime, compiled PHP code and native extension. See [standalone requirements and first-run extraction](https://nwidart.github.io/phpc/guides/executable/#macos-launcher). Single orders, empty batches and mixed streams with malformed and oversized records were verified against PHP 8.4.29 with an empty PATH and sandbox rules blocking Homebrew directories. A separate clean Mac remains untested.

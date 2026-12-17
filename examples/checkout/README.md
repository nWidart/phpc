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

The caller supplies prices and any approved discount. Zend checks that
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
- Each physical line gets one JSON response on stdout, in input order, as soon as the record is processed. For example, a malformed second record yields `{"line":2,"error":"Syntax error"}`. Later records are still processed. A missing discount uses zero for that order.
- Exit status is 0 for an entirely valid stream, 1 if any order failed and 2 for usage or detected stream errors. On status 1 keep the successful results. Traces and stream diagnostics go to stderr.

The CLI decodes a single record, validates it and prices its decoded objects directly. It does not collect the batch or build a second array of line items. The same validation and pricing functions serve both modes. JSON parsing and validation stay in Zend. The compiler reads ordinary integer properties of `stdClass` rows only after checking their runtime representation. The [batch benchmark](../../benchmarks/checkout/batch.md) includes input, validation, pricing, output and startup.

## Native dispatch

~~~sh
cargo build --release --locked
target/release/phpc inspect examples/checkout/checkout.php
PHPC_TRACE=1 target/release/phpc run examples/checkout/checkout.php < examples/checkout/order.json
~~~

Expect `inspect` to list `lineTotal` then `checkout`. The traced run should
print just `phpc_native_1 native` on stderr. The compiler inlines `lineTotal`
inside the cart loop. Zend handles stdin, JSON, validation and output.
See the [warm checkout benchmark](../../benchmarks/checkout/README.md).

## Run as one macOS executable

Build with a fresh output filename on a supported Mac.

~~~sh
target/release/phpc standalone examples/checkout/checkout.php target/my-checkout
PHPC_TRACE=1 ./target/my-checkout < examples/checkout/order.json
./target/my-checkout --batch < examples/checkout/orders.ndjson
~~~

The executable reads JSON on stdin and includes the runtime, compiled PHP code and native extension. See [standalone requirements and first-run extraction](../../docs/standalone.md). Single orders, empty batches and mixed streams with malformed and oversized records were verified against PHP 8.4.29 with an empty PATH and sandbox rules blocking Homebrew directories. A separate clean Mac remains untested.

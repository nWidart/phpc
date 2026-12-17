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
~~~

The executable reads JSON on stdin and includes the runtime, compiled PHP code and native extension. See [standalone requirements and first-run extraction](../../docs/standalone.md). The sample, malformed JSON, an empty object and a maximum-size order were verified against PHP 8.4.29 with an empty PATH and sandbox rules blocking Homebrew directories. A separate clean Mac remains untested.

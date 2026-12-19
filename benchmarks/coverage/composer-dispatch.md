# Native call coverage in Composer applications

**Result:** Native execution covered 9 of 14 application calls and 9 of 1,199 observed calls including dependencies. The reference selected zero functions. The separate request-target case dispatched two vendor calls. Call counts do not measure speed.

**Setup:** PHP 8.3.38 and 8.4.29 on macOS arm64 with `-n`. The original report records one checked invocation per entry and no timing samples. The date, host load, CPU model and exact candidate revision are unknown.

**Status:** Historical. The [current matrix](apps/README.md) applies different wrapper selection rules. See the [later vendor analysis](vendor.md) for a separate experiment.

The historical driver compared three short PHP programs with stock PHP. They use Monolog 3.14.0, nikic/php-parser 5.10.0 and Guzzle PSR-7 3.7.0. The entry points are small application examples written for this experiment. The dependencies are unmodified Composer packages.

## Local results

PHP 8.3.38 and 8.4.29 on macOS arm64 gave the same counts with `php -n`. The reference compiler at `3de4f60` selected zero functions. The experimental build selected five application functions. All nine calls into them completed natively, with zero replays. All outputs matched stock PHP.

| Entry | Selected / distinct app functions called | Native / app calls | Vendor calls | Native / all PHP calls | Embedded modules loaded |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Import logs](apps/monolog.php) | 1 / 2 | 2 / 4 | 202 | 2 / 206 | 30 |
| [Public controller actions](apps/php-parser.php) | 2 / 3 | 4 / 5 | 692 | 4 / 697 | 45 |
| [HTTP range requests](apps/psr7.php) | 2 / 3 | 3 / 5 | 291 | 3 / 296 | 30 |
| Total across three CLI runs | 5 / 8 | 9 / 14 | 1,185 | 9 / 1,199 | 105 |

The native calls calculated imported row counts twice, classified action names three times, compared two names once, checked export paths twice and calculated the available response length once. The rest of the application and all vendor code ran in Zend. The five functions cover 64.3% of application calls and 0.75% of all observed calls. These counts give every invocation equal weight. They say nothing about elapsed time saved. The short runs include autoloading, so longer-lived workloads may look different.

The [observer](observer.c) saw 914 method calls, 270 closure calls and one free-function call in vendor code, including Composer. The separate `--inspect-vendor` probe inspected files defining the observed named functions in isolation. Three calls to Guzzle's status-code getter matched a selected kernel in isolation. Vendor compilation remains opt-in. The scanner classified the remaining named calls as 563 `unsupported_signature`, 249 `unsupported_header`, 43 `nested_scope`, 52 `unsupported_body` and five `unresolved_call`. Closures are counted separately. Each category describes the first check that failed. More checks can fail after that.

## Opt-in vendor dispatch

The separate [request-target workload](apps/targets.php) takes OPTIONS and CONNECT through Guzzle's `Rfc9112::isAsteriskFormRequestTarget`. A GET with a slash-prefixed target bypasses this check. The original driver opted in only `guzzlehttp/psr7` for this entry and left the original three workloads unchanged. PHP 8.3.38 and 8.4.29 each recorded two native vendor calls, three native application method calls and three native arrow calls, with zero replays among 272 observed PHP invocations. The moved PHP 8.4.29 embedded build loaded 23 VM modules and reproduced all eight native calls. This is a dispatch check without a speed claim.

The historical `--properties` mode also opted in Guzzle for the original PSR-7 range request and required three successful native `Response::getStatusCode` calls without fallback. This increased the native count for that workload to six. The [method measurements](method-calls.md) show why isolated getter coverage does not guarantee a speedup.

## Repeat the checks with current phpc

Install the [locked dependencies](apps/README.md). Run the following from the repository root.

~~~sh
cargo build --release --locked
python3 -B benchmarks/coverage/measure.py --guzzle
~~~

The [current driver](measure.py) checks stdout and stock call counts, then reconciles traced dispatch with and without the observer. It reports each policy separately. Add `--embedded` with the SDK configured to run moved executables without the source tree. The historical isolation scan and its `--inspect-vendor` switch are superseded by the [vendor study](vendor.md). The current driver uses `--guzzle` for both PSR-7 entries.

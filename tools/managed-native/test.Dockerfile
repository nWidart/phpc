# syntax=docker/dockerfile:1
# Use a native Linux amd64 or arm64 builder.
FROM debian:bookworm@sha256:1d04200c2ece1d4d75a2a6f8e11ebce7d86a2ae28b34bb2c9cbb3ee9f4953e75 AS base
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl

FROM base AS build
COPY tools/managed-native/ /probe/
COPY examples/demo.php /tmp/demo.php
USER 10001:10001
WORKDIR /tmp
RUN bash /probe/install.sh first
RUN --network=none bash /probe/test.sh

FROM base AS run
RUN apt-get install -y --no-install-recommends libxml2 libonig5 libsqlite3-0
COPY --from=build --chown=10001:10001 /tmp/demo /app/demo
USER 10001:10001
WORKDIR /tmp
RUN --network=none test ! -e demo.php && test ! -e /tmp/first && ! command -v php && ! command -v cc && \
    PATH='' PHPC_TRACE=1 /app/demo >result 2>trace && \
    grep -Fx 'Direct call: 42' result && grep -Fx 'Dynamic call: 42' result && \
    grep -Fx 'Zend handled overflow: add(): Return value must be of type int, float returned' result && \
    grep -Fx 'phpc_native_0 native' trace && grep -Fx 'phpc_native_0 fallback' trace

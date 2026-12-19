FROM rust:1.99-bookworm@sha256:e6f2cff35d0f309acf8433b4f05878ed77092602c5065cc81801177da0bb3a9c AS compiler
WORKDIR /work
COPY Cargo.toml Cargo.lock ./
COPY src/ src/
COPY examples/templates/http.json examples/templates/blade.php examples/templates/prepare.php examples/templates/
COPY examples/frameworks/laravel/bootstrap/compiled-views.php examples/frameworks/laravel/bootstrap/
RUN cargo build --release --locked --jobs 2

FROM debian:bookworm@sha256:1d04200c2ece1d4d75a2a6f8e11ebce7d86a2ae28b34bb2c9cbb3ee9f4953e75 AS tools
RUN apt-get update && \
    apt-get install -y --no-install-recommends build-essential pkg-config autoconf \
      bison re2c git ca-certificates python3 libxml2-dev libonig-dev libssl-dev \
      libsqlite3-dev zlib1g-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /work

FROM tools AS sdk
COPY experiments/embedded/build.py experiments/embedded/configure.sh experiments/embedded/load.inc experiments/embedded/runtime.mk experiments/embedded/
RUN rev="$(python3 -B -c 'from experiments.embedded.build import REV; print(REV)')" && \
    git init -q /php-src && \
    git -C /php-src fetch --depth=1 https://github.com/php/php-src.git "$rev" && \
    git -C /php-src checkout --detach FETCH_HEAD && \
    test "$(git -C /php-src rev-parse HEAD)" = "$rev"
RUN --network=none PHPC_JOBS=2 python3 -B experiments/embedded/build.py /php-src /sdk

FROM tools AS census
COPY --from=sdk /sdk/install /sdk/install
COPY --from=compiler /work/target/release/phpc target/release/phpc
ENV PHPC_EMBED_RUNTIME=/sdk/install
COPY examples/demo.php examples/demo.php
# The demo wrappers are native only without the default scalar cost rule.
RUN --network=none PHPC_COST_MODEL=0 target/release/phpc standalone --embedded --auto-extensions examples/demo.php /demo && chmod 555 /demo
COPY compatibility/*.py compatibility/match.php compatibility/
COPY compatibility/upstream/ compatibility/upstream/
USER 65534:65534

# The manual x86-64 workflow runs the upstream driver against this tree.
FROM census AS reviewed
COPY --from=sdk /php-src /php-src

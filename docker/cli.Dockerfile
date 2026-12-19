# Try run and inspect without installing a compiler. For standalone
# executables use the SDK builder in docker/Dockerfile.
FROM rust:1.99-bookworm@sha256:e6f2cff35d0f309acf8433b4f05878ed77092602c5065cc81801177da0bb3a9c AS compiler
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY src/ src/
COPY examples/ examples/
RUN cargo build --locked --release --bin phpc

FROM php:8.4-cli-bookworm@sha256:76d40944f2e0eb5757df955cb1d96d3001d35b1e160efc08cbcec1d804f551f1
ARG VERSION=local
LABEL org.opencontainers.image.source="https://github.com/nWidart/phpc" \
      org.opencontainers.image.version="${VERSION}"
COPY examples/demo.php /usr/local/share/phpc/demo.php
COPY --from=compiler /src/target/release/phpc /usr/local/bin/phpc
WORKDIR /app
ENTRYPOINT ["phpc"]
CMD ["run", "/usr/local/share/phpc/demo.php"]

# A source checkout and Docker are enough to try inspect and run before a
# release. Use the SDK builder in docker/Dockerfile for embedded executables.
FROM rust:1.99-bookworm@sha256:e6f2cff35d0f309acf8433b4f05878ed77092602c5065cc81801177da0bb3a9c AS compiler
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY src/ src/
COPY examples/ examples/
RUN cargo build --locked --release --bin phpc

FROM php:8.4-cli-bookworm@sha256:76d40944f2e0eb5757df955cb1d96d3001d35b1e160efc08cbcec1d804f551f1
COPY --from=compiler /src/target/release/phpc /usr/local/bin/phpc
WORKDIR /app
ENTRYPOINT ["phpc"]

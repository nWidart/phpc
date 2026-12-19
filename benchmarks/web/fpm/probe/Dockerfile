ARG CONTROL=scratch
FROM rust:1.99-bookworm@sha256:e6f2cff35d0f309acf8433b4f05878ed77092602c5065cc81801177da0bb3a9c AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 libcurl4-openssl-dev libxml2-dev libonig-dev libssl-dev libsqlite3-dev zlib1g-dev
WORKDIR /server
COPY server/ .
ENV CARGO_BUILD_JOBS=2
RUN cargo build --release --locked && cp target/release/libphpc_server_v1.a /plain.a
COPY probe /probe
RUN python3 /probe/patch.py
WORKDIR /app
COPY index.php quote.php ./
RUN --mount=type=bind,target=/dist cd /dist && sha256sum -c *.sha256 && \
    mkdir /sdk && tar xzf phpc-*.tar.gz --strip-components=1 -C /sdk
ENV PHPC_EMBED_RUNTIME=/sdk PATH="/sdk/bin:/probe:${PATH}"
RUN python3 /probe/sites.py

FROM ${CONTROL}
COPY --from=builder /sites/ /

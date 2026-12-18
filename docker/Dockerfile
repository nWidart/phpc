# Build each target with the release's SDK archive and checksum as the context.
FROM composer:2@sha256:7300b1d7254fa3d1db0d6b30f006f7898fc768f28db6720607cb66e59566032f AS composer
FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e AS base
ARG VERSION
LABEL org.opencontainers.image.source="https://github.com/nWidart/phpc" \
      org.opencontainers.image.version="${VERSION}"

FROM base AS sdk
RUN --mount=type=bind,target=/dist \
    cd /dist && name="phpc-web-sdk-${VERSION}-$(uname -m)-unknown-linux-gnu.tar.gz" && \
    test -s "$name" && test "$(sha256sum "$name")" = "$(cat "$name.sha256")" && \
    mkdir /opt/phpc && tar -xzf "$name" --strip-components=1 -C /opt/phpc

FROM base AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential ca-certificates git unzip libcurl4-openssl-dev libxml2-dev \
    libonig-dev libssl-dev libsqlite3-dev zlib1g-dev && rm -rf /var/lib/apt/lists/*
COPY --from=sdk /opt/phpc /opt/phpc
COPY --from=composer /usr/bin/composer /usr/local/bin/composer
ENV PHPC_EMBED_RUNTIME=/opt/phpc PATH="/opt/phpc/bin:${PATH}"
WORKDIR /build
RUN composer --no-plugins --version

FROM base AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates libcurl4 libxml2 libonig5 libssl3 libsqlite3-0 zlib1g && \
    rm -rf /var/lib/apt/lists/* && \
    install -d -m 0700 -o 10001 -g 10001 /var/lib/phpc
COPY --from=sdk /opt/phpc/licenses/ /usr/share/doc/phpc/
WORKDIR /app
ENV PHPC_HOST=0.0.0.0 PORT=8080 PHPC_STATE_DIR=/var/lib/phpc
EXPOSE 8080
USER 10001:10001
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s CMD ["/app/site", "healthcheck"]
ENTRYPOINT ["/app/site"]

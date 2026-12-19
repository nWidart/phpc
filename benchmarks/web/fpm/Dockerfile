# Use a private context containing the verified SDK and a git archive of stock PHP.
FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e AS fpm
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential pkg-config autoconf bison re2c ca-certificates libcurl4-openssl-dev \
    libxml2-dev libonig-dev libssl-dev libsqlite3-dev zlib1g-dev
WORKDIR /php
ADD php.tar .
COPY configure.sh .
RUN PHPC_JOBS=2 sh configure.sh --with-curl --with-pdo-mysql=mysqlnd --enable-fpm && \
    make install-fpm install-modules && cp modules/opcache.so /opcache.so

FROM fpm AS build
WORKDIR /sdk
RUN --mount=type=bind,target=/dist cd /dist && sha256sum -c *.sha256 && \
    tar -xzf phpc-web-sdk-*.tar.gz --strip-components=1 -C /sdk
ENV PHPC_EMBED_RUNTIME=/sdk PATH="/sdk/bin:${PATH}"
WORKDIR /app
COPY index.php quote.php ./
RUN phpc build --web -d memory_limit=128M index.php quote.php -o /site

FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates libcurl4 libxml2 libonig5 libssl3 libsqlite3-0 zlib1g && \
    rm -rf /var/lib/apt/lists/*
COPY --from=build /php/install/sbin/php-fpm /opcache.so /site /
COPY index.php quote.php pool.conf /app/
USER 10001:10001
WORKDIR /app

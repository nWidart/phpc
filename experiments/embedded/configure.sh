#!/bin/sh
# Run only in a private export of the pinned PHP sources.
set -eu
iconv=--with-iconv
if [ "$(uname -s)" = Darwin ]; then
    export PATH="/opt/homebrew/opt/bison/bin:$PATH"
    export PKG_CONFIG_PATH="/opt/homebrew/opt/openssl@3/lib/pkgconfig:/opt/homebrew/opt/oniguruma/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
    sdk=$(xcrun --show-sdk-path)
    export LIBXML_CFLAGS="-I$sdk/usr/include/libxml2"
    export LIBXML_LIBS="-lxml2"
    export SQLITE_CFLAGS="-I$sdk/usr/include"
    export SQLITE_LIBS="-lsqlite3"
    export CURL_CFLAGS="-I$sdk/usr/include"
    export CURL_LIBS="-lcurl"
    export CURL_FEATURES=SSL
    iconv="--with-iconv=$sdk/usr"
fi
export CFLAGS="-O2 -g0"
./buildconf --force
./configure --disable-all --disable-cgi --disable-phpdbg --enable-cli \
  --disable-zts --enable-opcache --disable-opcache-jit --enable-tokenizer \
  --enable-ctype --enable-filter --enable-session --enable-pdo --enable-posix \
  --enable-pcntl --enable-bcmath --enable-mbstring --with-openssl --with-zlib \
  "$@" \
  --with-libxml --enable-dom --enable-fileinfo "$iconv" \
  --enable-xml --enable-simplexml --enable-xmlreader --enable-xmlwriter \
  --with-sqlite3 --with-pdo-sqlite --enable-phar --enable-exif --enable-sockets --enable-shmop \
  --without-pear --prefix="$PWD/install"
make -j"${PHPC_JOBS:-6}"

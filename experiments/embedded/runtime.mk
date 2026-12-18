# The regular CLI + shared OPcache remain unmodified as the build-time compiler.
# Only the static archive gets the alternate entry point and memory reader.
EMBED_FLAGS = $(COMMON_FLAGS) $(CFLAGS_CLEAN) -DZEND_ENABLE_STATIC_TSRMLS_CACHE=1
embedded_cli.o: embedded_cli.c
	$(CC) -Isapi/cli $(EMBED_FLAGS) -c $< -o $@
embedded_%.o: embedded_%.c
	$(CC) -Iext/opcache $(EMBED_FLAGS) -DZEND_COMPILE_DL_EXT=1 -c $< -o $@

CORE = $(PHP_GLOBAL_OBJS:.lo=.o) $(PHP_BINARY_OBJS:.lo=.o) $(PHP_CLI_OBJS:.lo=.o)
CACHE = $(patsubst ext/opcache/%.lo,ext/opcache/.libs/%.o,$(shared_objects_opcache))
embedded: embedded_cli.o embedded_cache.o embedded_ini.o
	$(CC) $(COMMON_FLAGS) -E main/internal_functions_cli.c -o embedded_registry.i
ifeq ($(shell uname -s),Darwin)
	/usr/bin/libtool -static -o install/libphpc.a $^ \
	    $(filter-out sapi/cli/php_cli.o,$(CORE)) \
	    $(filter-out %/zend_file_cache.o %/zend_accelerator_module.o,$(CACHE)) \
	    /opt/homebrew/opt/openssl@3/lib/libssl.a /opt/homebrew/opt/openssl@3/lib/libcrypto.a \
	    /opt/homebrew/opt/oniguruma/lib/libonig.a
else
	$(AR) rcs install/libphpc.a $^ \
	    $(filter-out sapi/cli/php_cli.o,$(CORE)) \
	    $(filter-out %/zend_file_cache.o %/zend_accelerator_module.o,$(CACHE))
endif

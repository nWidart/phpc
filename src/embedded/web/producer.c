// Private build tool. Accept only the invocation emitted by launch::loader
// and vm.rs. The ordinary shared OPcache writes the build-time file cache.
#include "profile.h"

// The producer compiles but never serves requests.
static PHP_FUNCTION(phpc_handle_request)
{
    zend_throw_error(NULL, "phpc_handle_request() requires a web executable");
    RETURN_THROWS();
}

static size_t producer_write(const char *bytes, size_t length)
{
    return fwrite(bytes, 1, length, stdout);
}

int main(int argc, char **argv)
{
    struct php_ini_builder ini;
    php_ini_builder_init(&ini);
    php_ini_builder_define(&ini, "register_argc_argv=1");
    if (argc < 4 || strcmp(argv[1], "-n")) return 1;
    int i = 2;
    while (i + 1 < argc && !strcmp(argv[i], "-d")) {
        php_ini_builder_define(&ini, argv[i+1]);
        i += 2;
    }
    if (i + 1 >= argc || strcmp(argv[i], "-r")) return 1;
    const char *code = argv[i+1];
    if (i + 2 < argc && strcmp(argv[i+2], "--")) return 1;

    web_sapi.ub_write = producer_write;
    if (web_start(argv[0], &ini, NULL) == FAILURE) return 1;
    int result = 1;
    zend_first_try {
        if (i + 2 < argc) {
            SG(request_info).argc = argc - i - 2;
            SG(request_info).argv = &argv[i+2];
        }
        if (php_request_startup() == FAILURE) _Exit(1);
        SG(request_info).no_headers = true;
        PG(during_request_startup) = 0;
        zend_try {
            zend_eval_string_ex((char *)code, NULL, "phpc VM producer", true);
        } zend_end_try();
        php_request_shutdown(NULL);
        result = EG(exit_status);
        php_module_shutdown();
        sapi_shutdown();
    } zend_catch {
        _Exit(1);
    } zend_end_try();
    php_ini_builder_deinit(&ini);
    return result;
}

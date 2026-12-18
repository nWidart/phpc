// PHP 8.4 OPcache only starts for a fixed list of SAPI names. Use its
// CGI profile in both executables, without linking a CGI transport or
// registering CLI functions. The module table also contributes to the ID.
#include <php.h>
#include <main/php_main.h>
#include <main/php_ini_builder.h>
#include <Zend/zend_signal.h>

#ifdef ZTS
#error "The embedded web worker requires NTS PHP"
#endif

static void web_log(const char *message, int type)
{
    fprintf(stderr, "%s\n", message);
}

static sapi_module_struct web_sapi = {
    .name = "cgi-fcgi",
    .pretty_name = "phpc embedded web worker",
    .php_ini_ignore = 1,
    .php_ini_ignore_cwd = 1,
    .sapi_error = php_error,
    .log_message = web_log,
};

static zend_result web_start(const char *executable, struct php_ini_builder *ini,
                             zend_module_entry *module)
{
    zend_signal_startup();
    sapi_startup(&web_sapi);
    web_sapi.executable_location = (char *)executable;
    web_sapi.ini_entries = php_ini_builder_finish(ini);
    zend_result result;
    zend_first_try {
        result = php_module_startup(&web_sapi, module);
    } zend_catch {
        _Exit(EXIT_FAILURE);
    } zend_end_try();
    return result;
}

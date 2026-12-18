#include "web.h"
#include <php.h>
#include <unistd.h>

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
static const phpc_header form[] = {
    {"Host", "site.test:8443"}, {"content-type", "application/x-www-form-urlencoded"},
    {"Cookie", "first=a%20b"}, {"X-List", "one"}, {"cookie", "second=c"},
    {"x-list", "two"}, {"Authorization", "Basic dTpw"}, {"Proxy", "ignored"}
};
static const unsigned char data[] = "fields%5B%5D=one&fields%5B%5D=two+words";
static const phpc_header multipart[] = {{"Content-Type", "multipart/form-data; boundary=example"}};
static const unsigned char upload[] =
    "--example\r\nContent-Disposition: form-data; name=\"file\"; filename=\"data.bin\"\r\n"
    "Content-Type: application/octet-stream\r\n\r\na\0b\r\n--example--\r\n";

static bool ready(void *host)
{
    puts("ready");
    return true;
}

static int next(void *host, phpc_request *request)
{
    // The shutdown function changed directory. Even the host must see it restored.
    if (access("worker", X_OK)) return -1;
    size_t i = (*(size_t *)host)++;
    static const char *targets[] = {
        "/form?a=x%2By&b=2", "/overflow", "/exception", "/exit", "/success",
        "/upload", "/binary", "/head", "/success"
    };
    if (i == COUNT(targets)) return 0;
    *request = (phpc_request){
        .method = "GET", .target = targets[i], .protocol = "HTTP/1.1",
        .scheme = "http", .server_name = "site.test", .server = {"127.0.0.1", 8443},
        .peer = {"192.0.2.2", 2002}
    };
    if (i == 0) {
        request->method = "POST";
        request->scheme = "https";
        request->peer = (phpc_endpoint){"192.0.2.1", 2001};
        request->headers = form;
        request->header_count = COUNT(form);
        request->body = data;
        request->body_size = sizeof(data) - 1;
    } else if (i == 5) {
        request->method = "POST";
        request->headers = multipart;
        request->header_count = COUNT(multipart);
        request->body = upload;
        request->body_size = sizeof(upload) - 1;
    } else if (i == 6) {
        request->method = "PUT";
        request->body = (const unsigned char *)"a\0b";
        request->body_size = 3;
    } else if (i == 7) {
        request->method = "HEAD";
    }
    return 1;
}

static bool status(void *host, int code)
{
    printf("status %d\n", code);
    return true;
}

static bool header(void *host, const char *name, size_t n, const char *value, size_t v)
{
    printf("header %.*s=%.*s\n", (int)n, name, (int)v, value);
    return true;
}

static bool chunk(void *host, const char *data, size_t size)
{
    printf("chunk ");
    fwrite(data, 1, size, stdout);
    puts("");
    return !getenv("FAIL_WRITE");
}

static bool complete(void *host, int exit_status)
{
    printf("complete %d\n", exit_status);
    return true;
}

extern zend_module_entry phpc_module_entry;
// Faults are injected by this host only, through the real module lifecycle.
static zend_result (*start)(INIT_FUNC_ARGS);
static zend_result fail_start(INIT_FUNC_ARGS)
{
    start(INIT_FUNC_ARGS_PASSTHRU);
    zend_bailout();
}

static zend_result (*stop)(SHUTDOWN_FUNC_ARGS);
static zend_result lose_hook(SHUTDOWN_FUNC_ARGS)
{
    zend_resolve_path = NULL;
    return stop(SHUTDOWN_FUNC_ARGS_PASSTHRU);
}

int main(int argc, char **argv)
{
    setbuf(stdout, NULL);
    if (getenv("BAD_PROFILE")) phpc_module_entry.version = "mismatched";
    if (getenv("FAIL_START")) {
        start = phpc_module_entry.request_startup_func;
        phpc_module_entry.request_startup_func = fail_start;
    }
    if (getenv("LOSE_HOOK")) {
        stop = phpc_module_entry.request_shutdown_func;
        phpc_module_entry.request_shutdown_func = lose_hook;
    }
    const phpc_callbacks callbacks = {ready, next, status, header, chunk, complete};
    size_t count = 0;
    return phpc_web_run(argv[0], &callbacks, &count);
}

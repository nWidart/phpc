// Drives the same request sequence through a fresh or a persistent entry.
// Responses print one callback per line so the two runs compare as text.
#include "web.h"
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
#define REPEATS 50

static const phpc_header first[] = {
    {"Host", "site.test"}, {"Cookie", "c=d"}, {"X-Test", "yes"}, {"Authorization", "Basic dTpw"}
};
static const phpc_header form[] = {{"Content-Type", "application/x-www-form-urlencoded"}};
static const unsigned char fields[] = "x=1&y%5B%5D=2";
static const phpc_header multipart[] = {{"Content-Type", "multipart/form-data; boundary=example"}};
static const unsigned char upload[] =
    "--example\r\nContent-Disposition: form-data; name=\"file\"; filename=\"data.bin\"\r\n"
    "Content-Type: application/octet-stream\r\n\r\na\0b\r\n--example--\r\n";

static const char *targets[] = {
    "/state?a=1&b=x", "/headers", "/state", "/buffers", "/state", "/upload", "/state",
    "/state?q=1", "/state", "/session", "/session", "/state", "/ini", "/state", "/warning",
    "/state", "/shutdown", "/state", "/state", "/static", "/static", "/exit", "/static",
    "/exception", "/state", "/fatal", "/state", "/global", "/state", "/save-path?/a",
    "/save-path?/a", "/state", "/save-path?/b", "/state",
};

static bool ready(void *host)
{
    puts("ready");
    return true;
}

static int next(void *host, phpc_request *request)
{
    // Requests that change directory must not leak it into the host.
    if (access("worker", X_OK)) return -1;
    size_t i = (*(size_t *)host)++;
    if (i == COUNT(targets) + REPEATS) return 0;
    static char repeat[32];
    const char *target = targets[i < COUNT(targets) ? i : 0];
    if (i >= COUNT(targets)) {
        snprintf(repeat, sizeof(repeat), "/state?i=%zu", i - COUNT(targets));
        target = repeat;
    }
    printf("request %s\n", target);
    *request = (phpc_request){
        .method = "GET", .target = target, .protocol = "HTTP/1.1", .scheme = "http",
        .server_name = "site.test", .server = {"127.0.0.1", 8080}, .peer = {"192.0.2.2", 2002}
    };
    if (i == 0) {
        request->scheme = "https";
        request->headers = first;
        request->header_count = COUNT(first);
    } else if (!strcmp(target, "/upload")) {
        request->method = "POST";
        request->headers = multipart;
        request->header_count = COUNT(multipart);
        request->body = upload;
        request->body_size = sizeof(upload) - 1;
    } else if (!strcmp(target, "/state?q=1")) {
        request->method = "POST";
        request->headers = form;
        request->header_count = COUNT(form);
        request->body = fields;
        request->body_size = sizeof(fields) - 1;
    } else if (i == 18) {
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
    return true;
}

static bool complete(void *host, int exit_status)
{
    printf("complete %d\n", exit_status);
    return true;
}

int main(int argc, char **argv)
{
    setbuf(stdout, NULL);
    const phpc_callbacks callbacks = {ready, next, status, header, chunk, complete};
    size_t count = 0;
    return phpc_web_run(argv[0], &callbacks, &count);
}

// Serves many requests to one persistent worker and prints each response body.
// Each body holds the worker's heap usage, which must stay flat, and the
// request number as filter_input() and $_GET see it.
#include "web.h"
#include <stdio.h>

#define REQUESTS 3000

static const phpc_header headers[] = {
    {"Host", "site.test"}, {"Cookie", "a=b; c=d"}, {"Authorization", "Basic dTpw"},
    {"X-Padding", "0123456789012345678901234567890123456789012345678901234567890123456789"},
};

static bool ready(void *host)
{
    return true;
}

static int next(void *host, phpc_request *request)
{
    size_t i = (*(size_t *)host)++;
    if (i == REQUESTS) return 0;
    static char target[64];
    snprintf(target, sizeof(target), "/memory/path?i=%zu&b%%5B%%5D=2", i);
    *request = (phpc_request){
        .method = "GET", .target = target, .protocol = "HTTP/1.1",
        .scheme = "http", .server_name = "site.test", .server = {"127.0.0.1", 8080},
        .peer = {"192.0.2.2", 2002}, .headers = headers,
        .header_count = sizeof(headers) / sizeof(*headers),
    };
    return 1;
}

static bool status(void *host, int code)
{
    return code == 200;
}

static bool header(void *host, const char *name, size_t n, const char *value, size_t v)
{
    return true;
}

static bool chunk(void *host, const char *data, size_t size)
{
    fwrite(data, 1, size, stdout);
    return true;
}

static bool complete(void *host, int exit_status)
{
    puts("");
    return exit_status == 0;
}

int main(int argc, char **argv)
{
    const phpc_callbacks callbacks = {ready, next, status, header, chunk, complete};
    size_t count = 0;
    return phpc_web_run(argv[0], &callbacks, &count);
}

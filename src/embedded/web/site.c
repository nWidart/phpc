// The Rust archive owns the listener, re-exec and private worker protocol.
// Pass the linked SAPI explicitly so the archive also works without PHP.
#include "web.h"
#include <signal.h>

extern int phpc_site_main_v1(int, char **, int (*)(const char *, const phpc_callbacks *, void *));

int main(int argc, char **argv)
{
    signal(SIGPIPE, SIG_IGN);
    return phpc_site_main_v1(argc, argv, phpc_web_run);
}

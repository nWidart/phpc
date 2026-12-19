#!/usr/bin/env python3
"""Build a private embedded toolchain from an exact, local php-src commit."""
import argparse
from pathlib import Path
import platform
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
REV = "7d70f887545452179c543abf44c97d643498f62d"  # php-8.4.29


def change(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"unexpected PHP source at {before!r}")
    return text.replace(before, after)


def splice(text, start, end, replacement):
    left = text.index(start)
    right = text.index(end, left)
    return change(text, text[left:right], replacement)


def adapt(root):
    # Keep the CLI SAPI's option handling, streams, shutdown and exit semantics.
    cli = (root / "sapi/cli/php_cli.c").read_text()
    cli = change(cli, "int main(int argc, char *argv[])", "int phpc_cli_main(int argc, char *argv[])")
    cli = change(cli, "return php_module_startup(sapi_module, NULL);", """
    extern zend_module_entry phpc_module_entry;
    return php_module_startup(sapi_module, &phpc_module_entry);""")
    cli = splice(cli, "static zend_result cli_seek_file_begin(", "\n}", """
static zend_result cli_seek_file_begin(zend_file_handle *file_handle, char *script_file)
{
    zend_stream_init_filename(file_handle, script_file);
    file_handle->primary_script = 1;
    return SUCCESS;""")
    # The synthetic argument vector isn't the kernel's contiguous argv.
    cli = change(cli, "argv = save_ps_args(argc, argv);", "")
    cli = change(cli, "cleanup_ps_args(argv);", "")
    (root / "embedded_cli.c").write_text(cli)

    opcache = root / "ext/opcache"
    ini = (opcache / "zend_accelerator_module.c").read_text()
    ini = splice(ini, "static ZEND_INI_MH(OnUpdateFileCache)\n{", "OnUpdateString(entry,", """
static ZEND_INI_MH(OnUpdateFileCache)
{
    if (new_value && !zend_string_equals_literal(new_value, "memory")) return FAILURE;
    """)
    (root / "embedded_ini.c").write_text(ini)

    cache = (opcache / "zend_file_cache.c").read_text()
    cache = splice(cache, "int zend_file_cache_script_store(", "\n}", """
int zend_file_cache_script_store(zend_persistent_script *script, bool in_shm)
{
    return FAILURE;""")
    cache = splice(cache, "void zend_file_cache_invalidate(", "\n}", """
void zend_file_cache_invalidate(zend_string *full_path)
{""")
    cache = splice(cache, "filename = zend_file_cache_get_bin_file_path(full_path);",
                   "if (!file_cache_only &&", (HERE / "load.inc").read_text())
    cache = change(cache, "zend_string *full_path = file_handle->opened_path;\n\tint fd;",
                   "zend_string *full_path = file_handle->opened_path;")
    cache = change(cache, "unsigned int actual_checksum;", "")
    (root / "embedded_cache.c").write_text('#include <zlib.h>\n' + cache)


def selection_files(root):
    # Use the configured order, including PHP's special names for standard and zlib.
    source = (root / "main/internal_functions_cli.c").read_text()
    names = re.findall(r"^\s*phpext_(\w+)_ptr,", source, re.M)
    expanded = (root / "embedded_registry.i").read_text()
    table = expanded.split("php_builtin_extensions[] = {", 1)[1].split("};", 1)[0]
    symbols = re.findall(r"&([a-zA-Z0-9_]+),", table)
    if not names or len(names) != len(symbols):
        raise ValueError("unrecognized PHP module table")
    shutil.copyfile(root / "sapi/cli/php_cli.o", root / "install/producer.o")
    (root / "install/modules.tsv").write_text("".join(
        f"{name}\t{symbol}\n" for name, symbol in zip(names, symbols)))


def finish(root):
    subprocess.run(["make", "install-cli", "install-headers", "install-programs", "install-modules"],
                   cwd=root, check=True)
    adapt(root)
    subprocess.run(["make", "-f", "Makefile", "-f", HERE / "runtime.mk", "embedded"],
                   cwd=root, check=True)
    selection_files(root)
    arch = platform.machine().replace("arm64", "aarch64")
    system = platform.system().lower()
    (root / "install/embedded.version").write_text(f"phpc-8.4.29-{system}-{arch}-v2\n")
    print(f"export PHPC_EMBED_RUNTIME={root}/install")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", action="store_true", help="include curl and PDO MySQL for phpc SDKs")
    parser.add_argument("php_src", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if (platform.system(), platform.machine()) not in {("Darwin", "arm64"),
                                                       ("Linux", "aarch64"), ("Linux", "x86_64")}:
        parser.error("requires macOS arm64 or Linux aarch64/x86_64")
    root = args.output.resolve()
    if any(c.isspace() for c in str(root)):
        parser.error("PHP build directory cannot contain whitespace")
    root.mkdir()
    with subprocess.Popen(["git", "-C", args.php_src, "archive", REV], stdout=subprocess.PIPE) as git:
        subprocess.run(["tar", "-xf", "-"], stdin=git.stdout, cwd=root, check=True)
        if git.wait():
            raise SystemExit("missing php-8.4.29 in the local repository")
    extra = ["--with-curl", "--with-pdo-mysql=mysqlnd"] if args.web else []
    subprocess.run(["sh", HERE / "configure.sh", *extra], cwd=root, check=True)
    finish(root)


if __name__ == "__main__":
    main()

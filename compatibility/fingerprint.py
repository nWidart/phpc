"""Runtime evidence for PHPT reports. Never dump phpinfo or the process environment."""
import hashlib
import json
from pathlib import Path
import platform
import shutil


# The CLI and the SDK can share PHP_VERSION but use different libraries.
PROBE = r"""
$modules = [];
foreach (get_loaded_extensions() as $name) {
    $modules[strtolower($name)] = phpversion($name) ?: null;
}
$libraries = ['pcre' => PCRE_VERSION, 'timezone' => timezone_version_get()];
foreach (['LIBXML_LOADED_VERSION', 'OPENSSL_VERSION_TEXT', 'ZLIB_VERSION', 'ICONV_VERSION',
          'INTL_ICU_VERSION', 'MB_ONIGURUMA_VERSION', 'SODIUM_LIBRARY_VERSION'] as $name) {
    if (defined($name)) $libraries[$name] = (string)constant($name);
}
if (class_exists('SQLite3', false)) $libraries['sqlite'] = SQLite3::version()['versionString'];
if (function_exists('curl_version')) $libraries['curl'] = curl_version()['version'];
echo json_encode(['php' => PHP_BINARY, 'version' => PHP_VERSION, 'os' => PHP_OS_FAMILY,
    'int_size' => PHP_INT_SIZE, 'zts' => (bool)PHP_ZTS, 'debug' => (bool)PHP_DEBUG,
    'modules' => $modules, 'libraries' => $libraries,
    'opcache' => ini_get('extension_dir') . '/opcache.so'], JSON_THROW_ON_ERROR);
"""


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def runtime(checked, cwd, timeout, sdk=None):
    if sdk is None:
        php = "php"
        config = shutil.which("php-config")
        if not config:
            raise ValueError("php-config missing from PATH")
    else:
        php, config = sdk / "bin/php", sdk / "bin/php-config"
    info = json.loads(checked("PHP probe", [php, "-n", "-r", PROBE], cwd, timeout))
    info.update(machine=platform.machine(), php_sha256=sha256(info["php"]),
                php_config_sha256=sha256(config), opcache_sha256=sha256(info.pop("opcache")))
    return info


def embedded(checked, cwd, timeout, root, auto):
    if not root:
        raise ValueError("--embedded requires PHPC_EMBED_RUNTIME")
    sdk = Path(root)
    version = (sdk / "embedded.version").read_text().strip()
    info = dict(version=version, runtime=runtime(checked, cwd, timeout, sdk),
                libphpc_sha256=sha256(sdk / "libphpc.a"))
    del info["runtime"]["php"]
    # The original fixed-profile macOS SDK predates registry selection.
    if auto or version != "phpc-8.4.29-arm64-v1":
        info.update(registry_sha256=sha256(sdk / "modules.tsv"),
                    producer_sha256=sha256(sdk / "producer.o"))
    return info

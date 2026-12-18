--TEST--
OpenSSL digests return raw bytes or hex and reject unknown algorithms
--EXTENSIONS--
openssl
--FILE--
<?php
set_error_handler(function ($severity, $message) {
    echo $severity, ' ', $message, "\n";
    return true;
});
try {
    var_dump(openssl_digest('abc', 'no-such-digest'));
} finally {
    restore_error_handler();
}
echo bin2hex(openssl_digest('abc', 'sha256', true)), "\n";
echo openssl_digest('abc', 'sha256'), "\n";
--EXPECT--
2 openssl_digest(): Unknown digest algorithm
bool(false)
ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad
ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad

--TEST--
Session abort discards an update before a read-only reopen
--EXTENSIONS--
session
--FILE--
<?php
session_save_path(getcwd());
session_id('offline-case');
$options = ['use_cookies' => false, 'cache_limiter' => '', 'gc_probability' => 0];
session_start($options);
$_SESSION['data'] = ["a\0b", 42];
session_write_close();
session_start($options);
unset($_SESSION['data']);
session_abort();
session_start($options + ['read_and_close' => true]);
var_dump(session_status() === PHP_SESSION_NONE);
echo json_encode($_SESSION), "\n";
--CLEAN--
<?php unlink('sess_offline-case'); ?>
--EXPECT--
bool(true)
{"data":["a\u0000b",42]}

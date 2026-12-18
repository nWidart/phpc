--TEST--
Suppressed warnings, custom error handlers and restoration
--FILE--
<?php
set_error_handler(function ($level, $message) {
    echo (error_reporting() & $level) ? 'visible ' : 'suppressed ';
    echo $message, "\n";
    return true;
});
try {
    @trigger_error('one', E_USER_WARNING);
    trigger_error('two', E_USER_NOTICE);
} finally {
    restore_error_handler();
}
?>
--EXPECT--
suppressed one
visible two

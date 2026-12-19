<?php
declare(strict_types=1);

// Boot once, then handle requests until phpc_handle_request() returns false.
define('WORKER_CWD', getcwd());
require __DIR__.'/app.php';
error_log('boot worker');
$handler = static function (): void {
    respond();
};
while (phpc_handle_request($handler, ['session.save_path'])) {
    // Between requests output goes to the log, never to a client.
}

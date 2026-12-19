<?php
declare(strict_types=1);

define('WORKER_CWD', getcwd());
require __DIR__.'/app.php';
error_log('boot fresh');
respond();

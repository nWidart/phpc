<?php
/**
 * Plugin Name: Fixture greeting
 * Version: 1.0
 */

// Neither this comment nor the body belongs in public metadata.
return [
    'activate' => static function (string $state): void {
        file_put_contents($state, basename(__FILE__) . ':!');
    },
    'render' => static fn(string $suffix): string => 'Hello' . $suffix,
];

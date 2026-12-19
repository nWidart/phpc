<?php
/**
 * Plugin Name: Fixture greeting
 * Version: 1.0
 */

register_activation_hook(__FILE__, static function () {
    add_option('fixture_suffix', '!');
});

$part = 'greeting';
require __DIR__ . '/includes/' . $part . '.inc';

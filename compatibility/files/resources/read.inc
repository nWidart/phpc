<?php
function greeting(): string {
    return parse_ini_file(__DIR__ . '/settings.ini')['message'];
}

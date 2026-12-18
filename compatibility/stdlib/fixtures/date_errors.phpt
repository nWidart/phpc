--TEST--
Bad date syntax, normalization warnings and successful parse reset
--EXTENSIONS--
date
--FILE--
<?php
foreach (['2023-02-29', '2024-02-xy', '2024-02-29'] as $input) {
    $parsed = DateTimeImmutable::createFromFormat('!Y-m-d', $input, new DateTimeZone('UTC'));
    $errors = DateTimeImmutable::getLastErrors();
    echo $parsed ? $parsed->format('Y-m-d') : 'invalid', '/';
    echo $errors ? $errors['warning_count'] . '/' . $errors['error_count'] : 'clean', "\n";
}
?>
--EXPECT--
2023-03-01/1/0
invalid/0/2
2024-02-29/clean

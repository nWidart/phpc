--TEST--
Reflection reports a required class's filename and its byte length
--FILE--
<?php
require __DIR__ . '/resources/subject.inc';
var_dump((new ReflectionClass(Subject::class))->getFileName());
--EXPECTF--
string(%d) "%sresources/subject.inc"

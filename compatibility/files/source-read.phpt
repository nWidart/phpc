--TEST--
Entry and reflected module source bytes remain readable after relocation
--FILE--
<?php
require __DIR__ . '/resources/subject.inc';
$module = (new ReflectionClass(Subject::class))->getFileName();
$entry = file_get_contents(__FILE__);
if (!str_starts_with($entry, "<?php\nrequire ")) {
    throw new Exception('entry source unavailable');
}
echo file_get_contents($module);
--EXPECT--
<?php
final class Subject {}

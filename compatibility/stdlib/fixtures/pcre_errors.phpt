--TEST--
Invalid UTF-8 and offsets differ from no match and a subsequent match
--EXTENSIONS--
pcre
--FILE--
<?php
foreach ([["\xff", 0], ["é", 1], ["é", 0], ["éa", 0]] as [$text, $offset]) {
    $result = preg_match('/a/u', $text, $matches, 0, $offset);
    var_dump($result, preg_last_error());
}
?>
--EXPECT--
bool(false)
int(4)
bool(false)
int(5)
int(0)
int(0)
int(1)
int(0)

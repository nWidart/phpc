--TEST--
Unicode matches expose byte offsets and unmatched named captures
--EXTENSIONS--
pcre
--FILE--
<?php
$flags = PREG_SET_ORDER | PREG_OFFSET_CAPTURE | PREG_UNMATCHED_AS_NULL;
$count = preg_match_all('/(?<name>\p{L}+)(?:=(?<n>\d+))?/u', 'é=5 β A=0', $rows, $flags);
echo "$count\n";
foreach ($rows as $row) {
    [$name, $start] = $row['name'];
    [$n, $offset] = $row['n'];
    echo "$name@$start ", $n ?? 'none', "@$offset\n";
}
?>
--EXPECT--
3
é@0 5@3
β@5 none@-1
A@8 0@10

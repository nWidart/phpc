--TEST--
A skipped branch must not compile its invalid dependency
--FILE--
<?php
try {
    if ($argc > 1) {
        require __DIR__ . '/resources/invalid.inc';
    }
    echo "skipped\n";
} finally {
    fwrite(STDERR, "cleanup\n");
    echo "done\n";
}
exit(19);
--EXPECT--
skipped
done

<?php
declare(strict_types=1);

function updateAdler32(string $chunk, int $previous): int
{
    $a = $previous & 65535;
    $b = intdiv($previous, 65536) & 65535;
    $length = strlen($chunk);
    for ($i = 0; $i < $length; ++$i) {
        $a = ($a + ord($chunk[$i])) % 65521;
        $b = ($b + $a) % 65521;
    }
    return $b * 65536 + $a;
}

$checksum = 1;
while (!feof(STDIN)) {
    $chunk = fread(STDIN, 65536);
    if ($chunk === false || ($chunk === '' && !feof(STDIN))) {
        fwrite(STDERR, "Cannot read input\n");
        exit(1);
    }
    if ($chunk !== '') {
        $checksum = updateAdler32($chunk, $checksum);
    }
}
printf("%08x\n", $checksum);

<?php
declare(strict_types=1);

function remainingBytes(string $body, int $offset): int
{
    return strlen($body) - $offset;
}

function length(string $body): int { return strlen($body); }
function firstByte(string $body): int { return ord($body[0]); }
function twoBytes(string $s): int { return ord($s[0]) + ord($s[1]); }
function threeBytes(string $s): int { return ord($s[0]) + ord($s[1]) + ord($s[2]); }
function halve(int $n): int { return intdiv($n, 2); }
function masked(int $n): int { return ($n * 7 + 3) & 127; }
function fee(int $n): int { return (($n * 7 + 3) & 127) + 1; }
function pair(string $body): int
{
    return remainingBytes($body, 3) + remainingBytes($body, 5);
}
function batch(string $body, int $n): int
{
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) {
        $sum += remainingBytes($body, $i);
    }
    return $sum;
}

class Limits
{
    public function remaining(int $limit, string $target): int
    {
        return $limit - strlen($target);
    }
    public function scale(int $n): int { return $n * 7; }
    public static function price(int $n): int { return $n * 7 + 3; }
}

$calls = (int) $argv[1];
$limits = new Limits();
$body = str_repeat("A\0", 64);
$result = [];
foreach (['bytes', 'length', 'remaining', 'instance', 'static', 'byte', 'two', 'three', 'divide', 'masked', 'fee', 'pair', 'batch'] as $case) {
    foreach ([$calls > 1 ? 1024 : 0, $calls] as $iterations) {
        $sum = 0;
        $start = hrtime(true);
        switch ($case) {
            case 'bytes':
                for ($i = 0; $i < $iterations; ++$i) { $sum += remainingBytes($body, 3); }
                break;
            case 'length':
                for ($i = 0; $i < $iterations; ++$i) { $sum += length($body); }
                break;
            case 'remaining':
                for ($i = 0; $i < $iterations; ++$i) { $sum += $limits->remaining(256, $body); }
                break;
            case 'instance':
                for ($i = 0; $i < $iterations; ++$i) { $sum += $limits->scale(2); }
                break;
            case 'static':
                for ($i = 0; $i < $iterations; ++$i) { $sum += Limits::price(2); }
                break;
            case 'byte':
                for ($i = 0; $i < $iterations; ++$i) { $sum += firstByte($body); }
                break;
            case 'two':
                for ($i = 0; $i < $iterations; ++$i) { $sum += twoBytes($body); }
                break;
            case 'three':
                for ($i = 0; $i < $iterations; ++$i) { $sum += threeBytes($body); }
                break;
            case 'divide':
                for ($i = 0; $i < $iterations; ++$i) { $sum += halve(17); }
                break;
            case 'masked':
                for ($i = 0; $i < $iterations; ++$i) { $sum += masked(24); }
                break;
            case 'fee':
                for ($i = 0; $i < $iterations; ++$i) { $sum += fee(24); }
                break;
            case 'pair':
                for ($i = 0; $i < $iterations; ++$i) { $sum += pair($body); }
                break;
            case 'batch':
                for ($i = 0; $i < $iterations; ++$i) { $sum += batch($body, 64); }
                break;
        }
        $elapsed = hrtime(true) - $start;
    }
    $result[] = [$case, $sum, $elapsed];
}
echo json_encode($result, JSON_THROW_ON_ERROR);

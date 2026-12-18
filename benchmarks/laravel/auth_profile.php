<?php
declare(strict_types=1);

// Synchronous nested calls only. Each completed child adds its self time
// once to $accounted. Parents subtract the change since entry, including
// grandchildren. No extra closures or changes to the middleware call chain.
final class AuthProfile
{
    public static array $samples = [];
    public static string $phase = 'bootstrap';
    private static int $accounted = 0;

    public static function begin(): array
    {
        return [self::$accounted, hrtime(true)];
    }

    public static function end(array $span, string $name): void
    {
        $elapsed = hrtime(true) - $span[1];
        $self = $elapsed - (self::$accounted - $span[0]);
        self::$accounted += $self;
        $key = self::$phase.'.'.$name;
        self::$samples[$key] ??= [0, 0, 0];
        ++self::$samples[$key][0];
        self::$samples[$key][1] += $elapsed;
        self::$samples[$key][2] += $self;
    }
}

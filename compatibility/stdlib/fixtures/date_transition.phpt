--TEST--
Calendar days and elapsed hours differ across a Brussels DST transition
--EXTENSIONS--
date
--FILE--
<?php
$start = new DateTimeImmutable('2024-03-30 12:15:00.123456', new DateTimeZone('Europe/Brussels'));
foreach (['P1D', 'PT24H'] as $duration) {
    $next = $start->add(new DateInterval($duration));
    echo $next->format('Y-m-d H:i:s.u P'), '/', $next->getTimestamp() - $start->getTimestamp(), "\n";
}
echo $start->format('Y-m-d H:i P');
?>
--EXPECT--
2024-03-31 12:15:00.123456 +02:00/82800
2024-03-31 13:15:00.123456 +02:00/86400
2024-03-30 12:15 +01:00

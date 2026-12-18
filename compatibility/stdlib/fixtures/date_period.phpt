--TEST--
Leap-day iteration with fixed UTC instants and timezone conversion
--EXTENSIONS--
date
--FILE--
<?php
$start = new DateTimeImmutable('2024-02-28T23:30:00Z');
$period = new DatePeriod($start, new DateInterval('P1D'), 2);
foreach ($period as $day) {
    echo $day->format('Y-m-d'), '/', $day->setTimezone(new DateTimeZone('Asia/Kathmandu'))->format('m-d H:i P'), "\n";
}
echo $start->diff($day)->format('%R%a');
?>
--EXPECT--
2024-02-28/02-29 05:15 +05:45
2024-02-29/03-01 05:15 +05:45
2024-03-01/03-02 05:15 +05:45
+2

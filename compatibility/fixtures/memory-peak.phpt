--TEST--
Live allocations grow the peak, releasing memory preserves the peak until reset
--FILE--
<?php
$start = memory_get_usage();
$peak = memory_get_peak_usage();
$allocated = str_repeat('x', 4 * 1024 * 1024);
$high = memory_get_peak_usage();
var_dump($start > 0, $peak >= $start, $high > $peak, $high >= memory_get_usage());
unset($allocated);
var_dump(memory_get_peak_usage() >= $high, memory_get_usage() < $high);
memory_reset_peak_usage();
var_dump(memory_get_peak_usage() < $high);
--EXPECT--
bool(true)
bool(true)
bool(true)
bool(true)
bool(true)
bool(true)
bool(true)

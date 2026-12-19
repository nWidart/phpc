--TEST--
Real VM refusal control for a payload read through the script path
--FILE--
<?php echo substr(file_get_contents($argv[0]), __COMPILER_HALT_OFFSET__); __halt_compiler();payload
--EXPECT--
payload

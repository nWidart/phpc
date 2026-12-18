--TEST--
After malformed XML, clear libxml errors and stream namespaced text
--EXTENSIONS--
xmlreader
--FILE--
<?php
libxml_use_internal_errors(true);
$reader = new XMLReader();
$reader->XML('<root></bad>', null, LIBXML_NONET);
while ($reader->read()) {}
var_dump(count(libxml_get_errors()) > 0);
$reader->close();
libxml_clear_errors();
$reader->XML('<x:a xmlns:x="urn:demo">a&amp;b</x:a>', null, LIBXML_NONET);
while ($reader->read()) {
    if ($reader->nodeType === XMLReader::ELEMENT) {
        echo $reader->namespaceURI, ' ', $reader->localName, ' ', $reader->readString(), "\n";
    }
}
var_dump(libxml_get_last_error());
--EXPECT--
bool(true)
urn:demo a a&b
bool(false)

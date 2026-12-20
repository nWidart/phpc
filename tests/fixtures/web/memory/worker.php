<?php
// Report the request heap and this request's raw input after each request.
$handler = static function (): void {
    header('Content-Type: text/plain');
    echo memory_get_usage(), ' ', filter_input(INPUT_GET, 'i'), ' ', $_GET['i'];
};
while (phpc_handle_request($handler)) {
}

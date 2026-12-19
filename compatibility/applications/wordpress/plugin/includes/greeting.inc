<?php
add_filter('fixture_greeting', static function ($text) {
    return $text . get_option('fixture_suffix');
});

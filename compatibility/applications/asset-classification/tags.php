<?php

// Lex without parsing first. A syntax error can hide a later, readable snippet.
$bytes = stream_get_contents(STDIN);
$tags = [];
foreach (PhpToken::tokenize($bytes) as $token) {
    if ($token->is([T_OPEN_TAG, T_OPEN_TAG_WITH_ECHO])) {
        $tags[] = [$token->pos, rtrim($token->text)];
    }
}
try {
    @PhpToken::tokenize($bytes, TOKEN_PARSE);
    $parses = true;
} catch (ParseError $error) {
    $parses = false;
}
echo json_encode([$tags, $parses], JSON_THROW_ON_ERROR);

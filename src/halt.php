<?php
// Source-free builds never ship the bytes after __halt_compiler(), so PHP code
// that reads them cannot keep its stock behavior. Accept a file only when the
// code before the halt provably cannot read anything: namespace declarations,
// blocks, inline HTML and echo or print of literal strings and numbers. Any other
// token, including a name, variable, call, include or magic constant, is
// unproven. Bytes after the halt are inert and play no part in the decision.
// Returns null when the file has no halt, is accepted or is invalid PHP that
// Zend rejects with its own diagnostic, and a refusal reason otherwise.
function phpc_halt_refusal(string $bytes): ?string
{
    $literal = [
        T_OPEN_TAG, T_OPEN_TAG_WITH_ECHO, T_CLOSE_TAG, T_INLINE_HTML,
        T_WHITESPACE, T_COMMENT, T_DOC_COMMENT, T_NAMESPACE, T_ECHO, T_PRINT,
        T_CONSTANT_ENCAPSED_STRING, T_LNUMBER, T_DNUMBER,
    ];
    // Zend reports scanner warnings when it compiles the file.
    $tokens = @PhpToken::tokenize($bytes);
    $depth = 0;
    $namespace = false;
    $unproven = null;
    foreach ($tokens as $token) {
        if ($token->id === T_HALT_COMPILER) {
            // A nested halt is a compile error. Leave the diagnostic to Zend.
            return $depth === 0 ? $unproven : null;
        }
        // Count syntax tokens only. Inline HTML and strings may contain braces,
        // and "{$" and "${" interpolation also close with a '}' token.
        if ($token->is([ord('{'), T_CURLY_OPEN, T_DOLLAR_OPEN_CURLY_BRACES])) $depth++;
        if ($token->id === ord('}')) $depth--;
        if ($unproven !== null || $token->isIgnorable()) continue;
        if ($namespace && $token->is([T_STRING, T_NAME_QUALIFIED])) {
            $namespace = false;
            continue;
        }
        $namespace = $token->id === T_NAMESPACE;
        if (!$token->is($literal) && !in_array($token->text, [';', ',', '{', '}'], true)) {
            $unproven = "unproven `{$token->text}` on line {$token->line}";
        }
    }
    return null;
}

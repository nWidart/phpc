// A string-only snapshot can be captured by value. References would let a
// middleware change an unvisited step after Laravel normally captures it.
ZEND_BEGIN_ARG_INFO_EX(phpc_pipeline_args, 0, 0, 1)
    ZEND_ARG_INFO(0, pipes)
ZEND_END_ARG_INFO()

PHP_FUNCTION(phpc_pipeline)
{
    HashTable *pipes;
    ZEND_PARSE_PARAMETERS_START_EX(ZEND_PARSE_PARAMS_QUIET, 1, 1)
        Z_PARAM_ARRAY_HT(pipes)
    ZEND_PARSE_PARAMETERS_END_EX(RETURN_FALSE);

    if (!zend_array_is_list(pipes) || !zend_hash_num_elements(pipes) ||
        zend_hash_num_elements(pipes) > PHPC_PIPELINE_DEPTH) RETURN_FALSE;
    zval *pipe;
    ZEND_HASH_FOREACH_VAL(pipes, pipe) {
        if (!phpc_plain_name(pipe)) RETURN_FALSE;
    } ZEND_HASH_FOREACH_END();
    RETURN_TRUE;
}

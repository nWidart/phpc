<?php
if (!is_front_page() || !is_page() || !have_posts()) {
    exit(7);
}
the_post();
echo '<main><h1>', esc_html(get_the_title()), '</h1>';
get_template_part('message');
echo "</main>\n";

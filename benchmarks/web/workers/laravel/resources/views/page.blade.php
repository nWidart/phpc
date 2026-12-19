<p>shared: {{ $leak ?? 'none' }}</p>
<p>errors: {{ isset($errors) ? $errors->count() : 'unset' }}</p>
<pre>{{ json_encode($state) }}</pre>

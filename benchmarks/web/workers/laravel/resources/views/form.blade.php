<form method="post" action="/form">
@csrf
<input name="name" value="{{ old('name') }}">
@error('name')<p class="error">{{ $message }}</p>@enderror
<p>{{ $errors->count() }} errors, status: {{ session('status') ?? 'none' }}</p>
</form>

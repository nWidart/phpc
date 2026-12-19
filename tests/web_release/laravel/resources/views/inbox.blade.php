@vite(['resources/css/app.css', 'resources/js/app.js'])
<h1>Inbox A</h1>
<form action="/save" method="post" enctype="multipart/form-data">
    @csrf
    <input name="name"><input type="file" name="file"><button>Save</button>
</form>

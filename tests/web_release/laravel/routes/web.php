<?php

use Illuminate\Support\Facades\Route;

Route::view('/', 'inbox');
Route::post('/save', function () {
    $id = hash('sha256', session()->getId());
    request()->file('file')->move(storage_path('app/private'), $id);
    session(['name' => request('name')]);
    return redirect('/result');
});
Route::get('/result', function () {
    $file = storage_path('app/private/'.hash('sha256', session()->getId()));
    return response()->json([
        'name' => session('name'),
        'file' => is_file($file) ? file_get_contents($file) : null,
    ]);
});

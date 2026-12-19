<?php

use Illuminate\Http\Request;
use Illuminate\Support\Facades\App;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Cookie;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Route;
use Illuminate\Support\Facades\URL;
use Illuminate\Support\Facades\View;

// Each route reads or changes one kind of request state. The worker harness
// sends them from two cookie jars and compares every response with the
// fresh lifecycle.
$state = static fn (Request $request) => [
    'visits' => $request->session()->get('visits'),
    'status' => $request->session()->get('status'),
    'user' => Auth::user()?->email,
    'theme' => $request->cookie('theme'),
    'shared' => View::shared('leak'),
    'defaults' => URL::getDefaultParameters(),
    'locale' => App::getLocale(),
];

Route::get('/visit', function (Request $request) use ($state) {
    $request->session()->increment('visits');
    return $state($request);
});
Route::get('/state', $state);

Route::get('/form', fn () => view('form'));
Route::post('/form', function (Request $request) {
    $data = $request->validate(['name' => 'required|min:3']);
    return redirect('/form')->with('status', 'saved '.$data['name']);
});

Route::post('/login', function (Request $request) {
    Auth::loginUsingId((int) $request->input('id'));
    return redirect('/state');
});
Route::post('/logout', function (Request $request) {
    Auth::logout();
    $request->session()->invalidate();
    return redirect('/state');
});

Route::get('/cookie', function () {
    Cookie::queue('theme', 'dark', 60);
    return 'queued';
});
Route::get('/share', function (Request $request) use ($state) {
    View::share('leak', 'client data');
    URL::defaults(['team' => 'a']);
    return view('page', ['state' => $state($request)]);
});
Route::get('/page', fn (Request $request) => view('page', ['state' => $state($request)]));

Route::post('/upload', function (Request $request) {
    $file = $request->file('file');
    return [
        'note' => $request->input('note'),
        'name' => $file->getClientOriginalName(),
        'size' => $file->getSize(),
        'sha1' => sha1_file($file->getRealPath()),
    ];
});

Route::get('/fail', fn () => throw new RuntimeException('fixture failure'));
Route::get('/denied', fn () => abort(403));

// A fresh lifecycle discards both changes. The worker retires after each.
Route::get('/locale', function (Request $request) use ($state) {
    App::setLocale('fr');
    return $state($request);
});
Route::get('/transaction', function () {
    DB::beginTransaction();
    DB::table('users')->where('id', 1)->update(['name' => 'changed']);
    return DB::table('users')->where('id', 1)->value('name');
});
Route::get('/user', fn () => DB::table('users')->where('id', 1)->value('name'));

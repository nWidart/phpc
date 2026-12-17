package main

import (
	"fmt"
	laravel "go.laravel.com"
	"go.laravel.com/config"
	"go.laravel.com/routing"
	"go.laravel.com/web"
	"net/http/httptest"
	"os"
	"strconv"
	"strings"
	"time"
)

type Pricing struct{}

func (Pricing) Total(unit, qty int) int { return unit * qty }
func adjust(v int) int                  { return v + 99 }
func main() {
	n, _ := strconv.Atoi(os.Args[1])
	app, err := laravel.New(laravel.Options{Routes: laravel.Routes{Web: func(rt *routing.Router, c *config.Config) {
		p := Pricing{}
		rt.Get("/quote", func(r *web.Request) *web.Response {
			if !r.ExpectsJSON() {
				return web.Abort(400)
			}
			return web.JSON(map[string]any{"currency": r.Header.Get("X-Currency"), "total": adjust(p.Total(1200, 3))})
		}).Middleware(web.MiddlewareFunc(func(r *web.Request, next web.Next) *web.Response { r.Header.Set("X-Currency", "EUR"); return next(r) }))
	}}})
	if err != nil {
		panic(err)
	}
	var start time.Time
	var w *httptest.ResponseRecorder
	for i := 0; i <= n; i++ {
		if i == 1 {
			start = time.Now()
		}
		r := httptest.NewRequest("GET", "http://localhost/quote", nil)
		r.Header.Set("Accept", "application/json")
		w = httptest.NewRecorder()
		app.ServeHTTP(w, r)
		if w.Code != 200 {
			panic(w.Body.String())
		}
	}
	fmt.Fprintln(os.Stderr, time.Since(start).Nanoseconds())
	fmt.Println(strings.TrimSpace(w.Body.String()))
}

package main

import (
	"bufio"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"strconv"
	"strings"
	"time"

	laravel "go.laravel.com"
	"go.laravel.com/config"
	"go.laravel.com/crypt"
	"go.laravel.com/routing"
	"go.laravel.com/web"
)

type Pricing struct{}

// A map can serialize the fields in either order. The pool compares exact bytes.
type quote struct {
	Currency string `json:"currency"`
	Total    int    `json:"total"`
}

func (Pricing) Total(unit, qty int) int { return unit * qty }
func adjust(v int) int                  { return v + 99 }

func main() {
	pool := os.Args[1] == "--pool"
	var options laravel.Options
	if pool {
		key := os.Getenv("APP_KEY")
		if key == "" {
			key = crypt.GenerateKey(crypt.AES256CBC)
		}
		options.Logger = slog.New(slog.DiscardHandler)
		options.Env = config.NewEnv(map[string]string{
			"APP_ENV": "testing", "APP_DEBUG": "false", "APP_KEY": key,
			"SESSION_DRIVER": "memory", "CACHE_STORE": "memory", "QUEUE_CONNECTION": "sync",
			"OTEL_SDK_DISABLED": "true",
		})
	}
	options.Routes.Web = func(rt *routing.Router, c *config.Config) {
		p := Pricing{}
		rt.Get("/quote", func(r *web.Request) *web.Response {
			if !r.ExpectsJSON() {
				return web.Abort(400)
			}
			return web.JSON(quote{Currency: r.Header.Get("X-Currency"), Total: adjust(p.Total(1200, 3))})
		}).Middleware(web.MiddlewareFunc(func(r *web.Request, next web.Next) *web.Response { r.Header.Set("X-Currency", "EUR"); return next(r) }))
	}
	app, err := laravel.New(options)
	if err != nil {
		if pool {
			os.Exit(1)
		}
		panic(err)
	}
	if pool {
		if servePool(app) != nil {
			os.Exit(1)
		}
		return
	}
	n, _ := strconv.Atoi(os.Args[1])
	var start time.Time
	var w *httptest.ResponseRecorder
	for i := 0; i <= n; i++ {
		if i == 1 {
			start = time.Now()
		}
		w = dispatch(app)
		if w.Code != 200 {
			panic(w.Body.String())
		}
	}
	fmt.Fprintln(os.Stderr, time.Since(start).Nanoseconds())
	fmt.Println(strings.TrimSpace(w.Body.String()))
}

func dispatch(app *laravel.App) *httptest.ResponseRecorder {
	r := httptest.NewRequest("GET", "http://localhost/quote", nil)
	r.Header.Set("Accept", "application/json")
	w := httptest.NewRecorder()
	app.ServeHTTP(w, r)
	return w
}

const poolRequest = "GET /quote HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n\r\n"

func servePool(app *laravel.App) error {
	in := bufio.NewReader(os.Stdin)
	out := bufio.NewWriter(os.Stdout)
	for {
		for i := 0; i < len(poolRequest); i++ {
			b, err := in.ReadByte()
			if err == io.EOF && i == 0 {
				return nil
			}
			if err != nil || b != poolRequest[i] {
				return fmt.Errorf("invalid pool request")
			}
		}

		w := dispatch(app)
		if w.Code != http.StatusOK {
			return fmt.Errorf("unexpected status %d", w.Code)
		}
		h := w.Result().Header
		h.Del("Connection")
		h.Del("Transfer-Encoding")
		h.Set("Content-Length", strconv.Itoa(w.Body.Len()))
		out.WriteString("HTTP/1.1 200 OK\r\n")
		if err := h.Write(out); err != nil {
			return err
		}
		out.WriteString("\r\n")
		out.Write(w.Body.Bytes())
		if err := out.Flush(); err != nil {
			return err
		}
	}
}

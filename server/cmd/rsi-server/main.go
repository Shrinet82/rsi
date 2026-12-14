// Command rsi-server runs the RSI ticket system.
//
//	rsi-server serve        migrate, then serve on RSI_LISTEN
//	rsi-server migrate      apply pending migrations and exit
//	rsi-server setup-link   print a fresh first-admin setup link (only while no admin exists)
//	rsi-server backup       write an online backup to <RSI_DATA_DIR>/backups
//	rsi-server restore F    replace the database with backup F (server stopped; the current one is backed up first)
//	rsi-server healthcheck  exit 0 if /healthz answers on the local listener (for container healthchecks)
package main

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/Shrinet82/rsi/server/internal/brain"
	"github.com/Shrinet82/rsi/server/internal/config"
	"github.com/Shrinet82/rsi/server/internal/learning"
	"github.com/Shrinet82/rsi/server/internal/store"
	"github.com/Shrinet82/rsi/server/internal/web"
)

func main() {
	cmd := "serve"
	if len(os.Args) > 1 {
		cmd = os.Args[1]
	}
	if err := run(cmd); err != nil {
		fmt.Fprintln(os.Stderr, "rsi-server:", err)
		os.Exit(1)
	}
}

func run(cmd string) error {
	if cmd == "healthcheck" {
		return healthcheck(os.Getenv("RSI_LISTEN"))
	}
	if cmd == "restore" {
		if len(os.Args) != 3 {
			return errors.New("usage: rsi-server restore <backup file>   (stop the server first)")
		}
		dir := os.Getenv("RSI_DATA_DIR")
		if dir == "" {
			dir = "/data"
		}
		saved, err := store.Restore(context.Background(), dir, os.Args[2])
		if saved != "" {
			fmt.Println("previous database saved as", saved)
		}
		if err == nil {
			fmt.Println("restored", os.Args[2], "; start the server again")
		}
		return err
	}
	cfg, err := config.Load(os.Getenv)
	if err != nil {
		return err
	}
	log := slog.New(slog.NewJSONHandler(os.Stderr, &slog.HandlerOptions{Level: cfg.LogLevel}))
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	st, err := store.Open(ctx, cfg.DataDir)
	if err != nil {
		return err
	}
	defer st.Close()

	switch cmd {
	case "migrate", "serve":
		applied, err := st.Migrate(ctx)
		if err != nil {
			return err
		}
		if len(applied) > 0 {
			log.Info("migrations applied", "versions", applied)
		}
		if cmd == "migrate" {
			return nil
		}
		link, err := web.SetupLink(ctx, st, cfg.BaseURL.String(), time.Now())
		if err != nil {
			return err
		}
		if link != "" { // the one secret ever logged: it is how the first admin gets in (valid 24 h, single use)
			log.Info("no admin yet; open the setup link once", "setup link", link)
		}
		return serve(ctx, cfg, st, log)
	case "setup-link":
		link, err := web.SetupLink(ctx, st, cfg.BaseURL.String(), time.Now())
		if err != nil {
			return err
		}
		if link == "" {
			return errors.New("an admin already exists; no setup link is needed")
		}
		fmt.Println(link)
		return nil
	case "backup":
		path, err := st.Backup(ctx)
		if err == nil {
			fmt.Println(path)
		}
		return err
	default:
		return fmt.Errorf("unknown command %q (serve, migrate, setup-link, backup, restore, healthcheck)", cmd)
	}
}

func serve(ctx context.Context, cfg config.Config, st *store.Store, log *slog.Logger) error {
	var bc *brain.Client
	if cfg.BrainToken != "" {
		bc = brain.New(cfg.BrainURL, cfg.BrainToken)
	} else {
		log.Warn("RSI_BRAIN_TOKEN is not set: triage is off until it is")
	}
	learn := learning.New(st, bc, cfg.GateMinFresh, log)
	h, err := web.New(cfg, st, log, learn)
	if err != nil {
		return err
	}
	go learn.Run(ctx)
	srv := &http.Server{Addr: cfg.Listen, Handler: h, ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout: 30 * time.Second, WriteTimeout: 60 * time.Second, IdleTimeout: 120 * time.Second}
	errc := make(chan error, 1)
	go func() { errc <- srv.ListenAndServe() }()
	log.Info("listening", "addr", cfg.Listen, "base_url", cfg.BaseURL.String())
	select {
	case err := <-errc:
		return err
	case <-ctx.Done():
	}
	shutdown, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	if err := srv.Shutdown(shutdown); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	log.Info("stopped")
	return nil
}

func healthcheck(listen string) error {
	if listen == "" {
		listen = ":8080"
	}
	_, port, err := net.SplitHostPort(listen)
	if err != nil {
		return err
	}
	client := http.Client{Timeout: 3 * time.Second}
	resp, err := client.Get("http://127.0.0.1:" + port + "/healthz")
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("healthz returned %d", resp.StatusCode)
	}
	return nil
}

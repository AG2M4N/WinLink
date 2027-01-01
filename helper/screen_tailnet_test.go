//go:build tailnet

// The same as screen_test.go over a real tailnet: three nodes as WinLink starts them, with a control server and a relay of their own
// on this computer (the ones Tailscale's tests use), so without an account.
//
//	go test -tags tailnet -run Tailnet -v .        (Linux: both sides are this computer, so Sunshine answers at 127.0.0.2)
package main

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"net"
	"net/http/httptest"
	"os"
	"testing"
	"time"

	"tailscale.com/ipn/store/mem"
	"tailscale.com/net/netns"
	"tailscale.com/tsnet"
	"tailscale.com/tstest/integration"
	"tailscale.com/tstest/integration/testcontrol"
	"tailscale.com/types/logger"
)

func TestScreenOverATailnet(t *testing.T) {
	os.Setenv("TS_DEBUG_MTU", "1180") // (as tsembed.py does)
	netns.SetEnabled(false)
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	control := &testcontrol.Server{DERPMap: integration.RunDERPAndSTUN(t, logger.Discard, "127.0.0.1"), Logf: logger.Discard}
	control.HTTPTestServer = httptest.NewUnstartedServer(control)
	control.HTTPTestServer.Start()
	t.Cleanup(control.HTTPTestServer.Close)
	node := func(name string) (*tsnet.Server, string) {
		s := &tsnet.Server{Dir: t.TempDir(), ControlURL: control.HTTPTestServer.URL, Hostname: name, Store: new(mem.Store), Ephemeral: true, Logf: logger.Discard}
		t.Cleanup(func() { s.Close() })
		st, err := s.Up(ctx)
		if err != nil {
			t.Fatal(err)
		}
		return s, st.TailscaleIPs[0].String()
	}
	pc, pcIP := node("pc")
	laptop, laptopIP := node("laptop")
	stranger, _ := node("stranger")
	sunshineAt = "127.0.0.2"
	sunshine(t, sunshineAt, 24500)

	host, err := screenHost(pc, pcIP, laptopIP, 24500)
	if err != nil {
		t.Fatal(err)
	}
	defer host.Close()
	view, err := screenView(laptop, pcIP, 24500)
	if err != nil {
		t.Fatal(err)
	}
	defer view.Close()
	talks(t, net.Dial, "127.0.0.1", 24500, 1400) // (1400: more than fits into one of the tunnel's packets)

	// A picture's worth: as fast as it goes, in packets as large as Moonlight asks for there
	u, _ := net.Dial("udp", "127.0.0.1:24509")
	u.(*net.UDPConn).SetReadBuffer(4 << 20)
	packet, back, began := bytes.Repeat([]byte("x"), 1080), 0, time.Now()
	go func() {
		for time.Since(began) < 3*time.Second { // about 50 Mbit/s
			for range 12 {
				u.Write(packet)
			}
			time.Sleep(2 * time.Millisecond)
		}
	}()
	buf := make([]byte, 4096)
	for {
		u.SetReadDeadline(time.Now().Add(time.Second))
		if _, err := u.Read(buf); err != nil {
			break
		}
		back++
	}
	rate := float64(back*len(packet)*8) / 3 / 1e6
	t.Logf("pictures: %.0f Mbit/s there and back", rate)
	if rate < 15 {
		t.Errorf("too slow: %.1f Mbit/s", rate)
	}

	// Somebody else on the same tailnet doesn't get that far
	c, err := stranger.Dial(ctx, "tcp", fmt.Sprintf("%s:24500", pcIP))
	if err == nil {
		c.SetDeadline(time.Now().Add(5 * time.Second))
		if n, err := io.ReadAtLeast(c, make([]byte, 64), 1); err == nil {
			t.Errorf("somebody else got %d bytes", n)
		}
		c.Close()
	}
}

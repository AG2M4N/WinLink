package main

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"net"
	"strconv"
	"testing"
	"time"
)

// beside is a "tailnet" on this computer: every port lies 1000 higher there.
type beside struct{}

func up(addr string) string {
	host, port, _ := net.SplitHostPort(addr)
	n, _ := strconv.Atoi(port)
	return net.JoinHostPort(host, fmt.Sprint(n+1000))
}
func (beside) Dial(ctx context.Context, network, addr string) (net.Conn, error) {
	return (&net.Dialer{}).DialContext(ctx, network, up(addr))
}
func (beside) Listen(network, addr string) (net.Listener, error) {
	return net.Listen(network, up(addr))
}
func (beside) ListenPacket(network, addr string) (net.PacketConn, error) {
	return net.ListenPacket(network, up(addr))
}

// sunshine answers at its ports with what it gets, and says which port it was.
func sunshine(t *testing.T, host string, base int) {
	for _, d := range screenTCP {
		ln, err := net.Listen("tcp4", fmt.Sprintf("%s:%d", host, base+d))
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { ln.Close() })
		go func() {
			for {
				c, err := ln.Accept()
				if err != nil {
					return
				}
				go func() { fmt.Fprintf(c, "%+d:", d); io.Copy(c, c); c.Close() }()
			}
		}()
	}
	for _, d := range screenUDP {
		pc, err := net.ListenPacket("udp4", fmt.Sprintf("%s:%d", host, base+d))
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { pc.Close() })
		go func() {
			buf := make([]byte, 65536)
			for {
				n, from, err := pc.ReadFrom(buf)
				if err != nil {
					return
				}
				pc.WriteTo(append([]byte(fmt.Sprintf("%+d:", d)), buf[:n]...), from)
			}
		}()
	}
}

type dialer func(network, addr string) (net.Conn, error)

// talks checks that every port of the Sunshine at host:base is reached, by dial, with small and large things.
func talks(t *testing.T, dial dialer, host string, base, large int) {
	t.Helper()
	big := bytes.Repeat([]byte("0123456789abcdef"), 1<<16)
	for _, d := range screenTCP {
		c, err := dial("tcp", fmt.Sprintf("%s:%d", host, base+d))
		if err != nil {
			t.Fatalf("tcp %+d: %v", d, err)
		}
		c.SetDeadline(time.Now().Add(20 * time.Second))
		go c.Write(big)
		want := append([]byte(fmt.Sprintf("%+d:", d)), big...)
		got := make([]byte, len(want))
		if _, err := io.ReadFull(c, got); err != nil || !bytes.Equal(got, want) {
			t.Fatalf("tcp %+d: %v, or something else came back", d, err)
		}
		c.Close()
	}
	for _, d := range screenUDP {
		for who := range 2 { // (two senders, who each get their own answers)
			c, err := dial("udp", fmt.Sprintf("%s:%d", host, base+d))
			if err != nil {
				t.Fatalf("udp %+d: %v", d, err)
			}
			for _, size := range []int{1, 1100, large} {
				say, buf, ok := bytes.Repeat([]byte{byte('a' + who)}, size), make([]byte, 65536), false
				for range 20 { // (a packet may get lost: that's what UDP is like)
					c.Write(say)
					c.SetReadDeadline(time.Now().Add(500 * time.Millisecond))
					if n, err := c.Read(buf); err == nil && string(buf[:n]) == fmt.Sprintf("%+d:%s", d, say) {
						ok = true
						break
					}
				}
				if !ok {
					t.Fatalf("udp %+d: %d bytes didn't come back", d, size)
				}
			}
			c.Close()
		}
	}
}

func TestScreenHost(t *testing.T) {
	sunshine(t, "127.0.0.1", 24100)
	s, err := screenHost(beside{}, "127.0.0.1", "127.0.0.1", 24100)
	if err != nil {
		t.Fatal(err)
	}
	talks(t, net.Dial, "127.0.0.1", 25100, 8000)
	s.Close()
	if c, err := net.DialTimeout("tcp", "127.0.0.1:25100", time.Second); err == nil {
		c.Close()
		t.Error("closed, and still there")
	}
	again, err := screenHost(beside{}, "127.0.0.1", "127.0.0.1", 24100) // its ports are free again
	if err != nil {
		t.Fatal(err)
	}
	again.Close()
}

func TestScreenHostOnlyForOne(t *testing.T) {
	sunshine(t, "127.0.0.1", 24200)
	s, err := screenHost(beside{}, "127.0.0.1", "100.64.0.9", 24200)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	c, err := net.Dial("tcp", "127.0.0.1:25200")
	if err != nil {
		t.Fatal(err)
	}
	c.SetDeadline(time.Now().Add(3 * time.Second))
	if n, err := c.Read(make([]byte, 9)); err == nil {
		t.Errorf("somebody else got %d bytes", n)
	}
	u, _ := net.Dial("udp", "127.0.0.1:25209")
	u.Write([]byte("hello"))
	u.SetReadDeadline(time.Now().Add(500 * time.Millisecond))
	if n, err := u.Read(make([]byte, 99)); err == nil {
		t.Errorf("somebody else got a packet of %d", n)
	}
}

func TestScreenView(t *testing.T) {
	sunshine(t, "127.0.0.1", 25300) // over there
	s, err := screenView(beside{}, "127.0.0.1", 24300)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	talks(t, net.Dial, "127.0.0.1", 24300, 8000)
	if _, err := screenView(beside{}, "127.0.0.1", 24300); err == nil {
		t.Error("the same ports twice")
	}
	if _, err := screenView(beside{}, "example.com", 24400); err == nil {
		t.Error("a name instead of an address")
	}
}

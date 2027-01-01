// Pictures: a computer's screen, opened on another one (docs/streaming.md). Sunshine and Moonlight can't use a tailnet that lives inside
// WinLink, so what they send each other travels through here: three TCP ports and four UDP ones, which lie around Sunshine's.
package main

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/netip"
	"sync"
	"time"
)

// Sunshine's ports, counted from its first (src/stream_host.py): HTTPS, HTTP and RTSP; picture, control, sound and microphone.
var screenTCP, screenUDP = []int{-5, 0, 21}, []int{9, 10, 11, 13}

const screenIdle = 2 * time.Minute // a UDP sender that's been quiet for so long is gone

var sunshineAt = "127.0.0.1" // (somewhere else in the tests, where both sides are one computer)

// What's needed of tsnet.Server (and of plain sockets, in the tests).
type tailnet interface {
	Dial(ctx context.Context, network, addr string) (net.Conn, error)
	Listen(network, addr string) (net.Listener, error)
	ListenPacket(network, addr string) (net.PacketConn, error)
}

type openScreen struct {
	mu   sync.Mutex
	over bool
	all  map[interface{ Close() error }]bool
}

// add keeps it to be closed with the rest; false: that has happened already.
func (s *openScreen) add(c interface{ Close() error }) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.over {
		c.Close()
		return false
	}
	if s.all == nil {
		s.all = map[interface{ Close() error }]bool{}
	}
	s.all[c] = true
	return true
}

func (s *openScreen) drop(c interface{ Close() error }) {
	s.mu.Lock()
	delete(s.all, c)
	s.mu.Unlock()
	c.Close()
}

func (s *openScreen) Close() error {
	s.mu.Lock()
	all := s.all
	s.over, s.all = true, nil
	s.mu.Unlock()
	for c := range all {
		c.Close()
	}
	return nil
}

// screenHost: what the device at `from` sends to this one's Sunshine over the tailnet reaches it. Nobody else gets that far.
func screenHost(ts tailnet, self, from string, base int) (*openScreen, error) {
	who, err := netip.ParseAddr(from)
	if err != nil {
		return nil, fmt.Errorf("bad address %q", from)
	}
	let := func(a net.Addr) bool {
		ap, err := netip.ParseAddrPort(a.String())
		return err == nil && ap.Addr().Unmap() == who.Unmap()
	}
	return carry(base, let,
		func(port int) (net.Listener, error) {
			return ts.Listen("tcp4", net.JoinHostPort(self, fmt.Sprint(port)))
		},
		func(port int) (net.PacketConn, error) {
			return ts.ListenPacket("udp4", net.JoinHostPort(self, fmt.Sprint(port)))
		},
		func(ctx context.Context, network string, port int) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(ctx, network+"4", net.JoinHostPort(sunshineAt, fmt.Sprint(port)))
		})
}

// screenView: 127.0.0.1 at Sunshine's ports leads to the Sunshine of the device at `host`. They have to be the same numbers here as
// there, because Sunshine tells Moonlight which they are.
func screenView(ts tailnet, host string, base int) (*openScreen, error) {
	if _, err := netip.ParseAddr(host); err != nil {
		return nil, fmt.Errorf("bad address %q", host)
	}
	return carry(base, func(net.Addr) bool { return true },
		func(port int) (net.Listener, error) { return net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", port)) },
		func(port int) (net.PacketConn, error) {
			return net.ListenPacket("udp4", fmt.Sprintf("127.0.0.1:%d", port))
		},
		func(ctx context.Context, network string, port int) (net.Conn, error) {
			return ts.Dial(ctx, network, net.JoinHostPort(host, fmt.Sprint(port)))
		})
}

// carry listens at all of the ports and takes what comes to the same port on the other side, and back.
func carry(base int, let func(net.Addr) bool, listen func(int) (net.Listener, error), listenPacket func(int) (net.PacketConn, error),
	dial func(context.Context, string, int) (net.Conn, error)) (*openScreen, error) {
	if base < 1024 || base > 65000 {
		return nil, errors.New("bad port")
	}
	s := &openScreen{}
	for _, d := range screenTCP {
		port := base + d
		ln, err := listen(port)
		if err != nil {
			s.Close()
			return nil, fmt.Errorf("port %d: %w", port, err)
		}
		s.add(ln)
		go func() {
			for {
				in, err := ln.Accept()
				if err != nil {
					return
				}
				if !let(in.RemoteAddr()) || !s.add(in) {
					in.Close()
					continue
				}
				go func() {
					defer s.drop(in)
					ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
					out, err := dial(ctx, "tcp", port)
					cancel()
					if err != nil || !s.add(out) {
						return
					}
					defer s.drop(out)
					pipe(in, out)
				}()
			}
		}()
	}
	for _, d := range screenUDP {
		port := base + d
		pc, err := listenPacket(port)
		if err != nil {
			s.Close()
			return nil, fmt.Errorf("port %d: %w", port, err)
		}
		if big, ok := pc.(interface{ SetReadBuffer(int) error }); ok {
			big.SetReadBuffer(4 << 20) // a whole picture arrives at once
		}
		s.add(pc)
		go packets(s, pc, let, func() (net.Conn, error) {
			ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
			defer cancel()
			return dial(ctx, "udp", port)
		})
	}
	return s, nil
}

// packets: every sender gets a connection of its own to the other side, and the answers that come over it.
func packets(s *openScreen, pc net.PacketConn, let func(net.Addr) bool, dial func() (net.Conn, error)) {
	type flow struct {
		out  net.Conn
		last time.Time
	}
	var mu sync.Mutex
	flows := map[string]*flow{}
	buf := make([]byte, 64<<10)
	for {
		n, from, err := pc.ReadFrom(buf)
		if err != nil {
			if errors.Is(err, net.ErrClosed) || s.closed() {
				return
			}
			time.Sleep(2 * time.Millisecond) // (Windows says here that an earlier answer didn't arrive)
			continue
		}
		if !let(from) {
			continue
		}
		key := from.String()
		mu.Lock()
		f := flows[key]
		mu.Unlock()
		if f == nil {
			out, err := dial()
			if err != nil {
				continue
			}
			if !s.add(out) {
				return
			}
			if big, ok := out.(interface{ SetReadBuffer(int) error }); ok {
				big.SetReadBuffer(4 << 20)
			}
			f = &flow{out: out, last: time.Now()}
			mu.Lock()
			flows[key] = f
			mu.Unlock()
			go func() {
				back := make([]byte, 64<<10)
				for {
					out.SetReadDeadline(time.Now().Add(screenIdle))
					n, err := out.Read(back)
					mu.Lock()
					quiet := time.Since(f.last) > screenIdle
					mu.Unlock()
					if err != nil {
						var late net.Error
						if errors.Is(err, net.ErrClosed) || s.closed() || errors.As(err, &late) && late.Timeout() && quiet {
							break
						}
						time.Sleep(2 * time.Millisecond)
						continue
					}
					pc.WriteTo(back[:n], from)
				}
				mu.Lock()
				delete(flows, key)
				mu.Unlock()
				s.drop(out)
			}()
		}
		mu.Lock()
		f.last = time.Now()
		mu.Unlock()
		f.out.Write(buf[:n])
	}
}

func (s *openScreen) closed() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.over
}

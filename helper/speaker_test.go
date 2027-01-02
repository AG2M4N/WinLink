package main

import "testing"

func TestPlayed(t *testing.T) {
	const limit = 1 << 20
	r := record{generation: 3, offset: 65536, size: 3840, notifications: 2, channels: 2} // two times 10 ms, as Windows asks for it
	rings, at := 0, []uint32{}
	for range 6 {
		next, ring, ok := played(r, 960, limit)
		if !ok {
			t.Fatal("somebody plays")
		}
		if ring {
			rings++
		}
		r.position = next
		at = append(at, next)
	}
	if rings != 6 || at[0] != 1920 || at[1] != 0 || at[5] != 0 {
		t.Errorf("every half has to ring: %d times, %v", rings, at)
	}
	r.notifications, rings = 1, 0
	for range 6 {
		next, ring, _ := played(r, 960, limit)
		if ring {
			rings++
		}
		r.position = next
	}
	if rings != 3 {
		t.Errorf("only the end: %d times", rings)
	}
	r = record{generation: 3, size: 5000, notifications: 2, channels: 1, position: 4900} // one that doesn't divide evenly
	if next, ring, _ := played(r, 960, limit); next != 860 || !ring {
		t.Error("around the end:", next, ring)
	}
	for name, bad := range map[string]record{
		"nobody plays":      {generation: 2, size: 3840, channels: 2},
		"no buffer":         {generation: 3, channels: 2},
		"no channels":       {generation: 3, size: 3840},
		"past its end":      {generation: 3, size: 3840, channels: 2, position: 3840},
		"outside":           {generation: 3, size: 3840, channels: 2, offset: limit - 100},
		"so large it wraps": {generation: 3, size: 0xFFFFFFFF, channels: 2, offset: 65536},
	} {
		if _, _, ok := played(bad, 960, limit); ok {
			t.Error(name, "was taken for real")
		}
	}
}

package main

// What the driver and speaker_windows.go tell each other about a speaker (the driver's docs/behavior.md, A.7): the driver says
// whether somebody plays, and where the buffer is; we say how far it has been played.
type record struct {
	generation    uint32 // bit 0: it's playing. The rest counts the programs that have had it
	position      uint32 // in bytes
	_             uint32
	offset        uint32 // where the buffer starts
	size          uint32
	notifications uint32 // how often the program wants to hear of it each time the buffer is through
	channels      uint32
}

// played works out the next position after another `bytes` of every channel, and whether the program wants to hear of it: when
// its buffer has been played to the end, and in the middle too if it asked for two. ok is false if nobody plays, or if the numbers
// can't be right (programs can write there too). limit: where the memory for buffers ends.
func played(r record, bytes, limit uint32) (next uint32, ring, ok bool) {
	if r.generation&1 == 0 || r.size == 0 || r.channels == 0 || r.channels > 32 || r.position >= r.size ||
		r.offset > limit || r.size > limit-r.offset {
		return 0, false, false
	}
	step := uint64(bytes) * uint64(r.channels)
	next = uint32((uint64(r.position) + step) % uint64(r.size))
	half := r.size / 2
	ring = uint64(r.position)+step >= uint64(r.size) || r.notifications >= 2 && r.position < half && next >= half
	return next, ring, true
}

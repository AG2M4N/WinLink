// A speaker that plays into nothing, for as long as this program runs (docs/streaming.md, "Sound").
//
// Its driver is Synchronous Audio Router's. It makes a speaker for whoever holds its control interface open, and takes it away
// when that ends, however it ends. It has no clock of its own ("the host is the clock"), so this says every 10 ms that another
// 10 ms have been played. What was played doesn't matter here: Sunshine takes it from Windows before it gets this far.
//
// Only what the driver's docs/behavior.md describes is used; its appendix A has the numbers.
package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"runtime"
	"sync/atomic"
	"unsafe"

	"golang.org/x/sys/windows"
)

const (
	setLayout     = 0x0022C007
	makeEndpoint  = 0x0022C00B
	waitForEvents = 0x0022C00C

	rate   = 48000
	sample = 2          // bytes. (Windows mixes in 32 bits either way, and that's where Sunshine listens)
	period = rate / 100 // 10 ms, Windows' own
)

var (
	controlClass = windows.GUID{Data1: 0xC16E8D6C, Data2: 0xC4CC, Data3: 0x4C76, Data4: [8]byte{0xB1, 0x1C, 0x79, 0xB8, 0x41, 0x4E, 0xA9, 0x68}}

	kernel32     = windows.NewLazySystemDLL("kernel32.dll")
	createTimer  = kernel32.NewProc("CreateWaitableTimerExW")
	setTimer     = kernel32.NewProc("SetWaitableTimer")
	counter      = kernel32.NewProc("QueryPerformanceCounter")
	frequency    = kernel32.NewProc("QueryPerformanceFrequency")
	setProcess   = kernel32.NewProc("SetProcessInformation")
	audioThreads = windows.NewLazySystemDLL("avrt.dll").NewProc("AvSetMmThreadCharacteristicsW")
)

// bell: a program wants to hear when its buffer has been played.
type bell struct {
	handle     windows.Handle
	generation uint32 // which program's
}

// ask sends the driver a request and waits for the answer.
func ask(h windows.Handle, code uint32, in, out []byte) (int, error) {
	done, err := windows.CreateEvent(nil, 1, 0, nil)
	if err != nil {
		return 0, err
	}
	defer windows.CloseHandle(done)
	o := &windows.Overlapped{HEvent: done}
	var pin runtime.Pinner // (Windows writes there after the call has returned)
	defer pin.Unpin()
	pin.Pin(o)
	first := func(b []byte) *byte {
		if len(b) == 0 {
			return nil
		}
		pin.Pin(&b[0])
		return &b[0]
	}
	var n uint32
	err = windows.DeviceIoControl(h, code, first(in), uint32(len(in)), first(out), uint32(len(out)), &n, o)
	if err == windows.ERROR_IO_PENDING {
		err = windows.GetOverlappedResult(h, o, &n, true)
	}
	return int(n), err
}

func bytesOf[T any](v *T) []byte { return unsafe.Slice((*byte)(unsafe.Pointer(v)), unsafe.Sizeof(*v)) }

func speaker(name string) error {
	found, err := windows.CM_Get_Device_Interface_List("", &controlClass, windows.CM_GET_DEVICE_INTERFACE_LIST_PRESENT)
	if err != nil || len(found) == 0 || found[0] == "" {
		return errors.New("its driver isn't there")
	}
	path, err := windows.UTF16PtrFromString(found[0])
	if err != nil {
		return err
	}
	h, err := windows.CreateFile(path, windows.GENERIC_READ|windows.GENERIC_WRITE, windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE, nil,
		windows.OPEN_EXISTING, windows.FILE_FLAG_OVERLAPPED, 0)
	if err != nil {
		return fmt.Errorf("its driver can't be opened: %w", err)
	}

	layout := &struct{ size, period, rate, sample, least uint32 }{1 << 20, period * sample, rate, sample, 2}
	memory := &struct {
		address         unsafe.Pointer
		size, registers uint32
	}{}
	if _, err := ask(h, setLayout, bytesOf(layout), bytesOf(memory)); err != nil {
		return fmt.Errorf("its memory: %w", err)
	}
	end := &struct {
		kind, index, channels uint32
		id, name              [64]uint16
	}{kind: 2, channels: 2} // (2: it plays)
	copy(end.id[:63], windows.StringToUTF16("winlink-silent"))
	copy(end.name[:63], windows.StringToUTF16(name))
	if _, err := ask(h, makeEndpoint, bytesOf(end), nil); err != nil {
		return fmt.Errorf("the speaker itself: %w", err)
	}

	var ringer atomic.Pointer[bell]
	go func() { // programs that want to hear of it: each time another one comes, the driver hands over what to ring
		for {
			var got [8]struct {
				handle windows.Handle
				whose  uint64 // below: generation; above: which speaker
			}
			n, err := ask(h, waitForEvents, nil, bytesOf(&got))
			if err != nil {
				return
			}
			for _, g := range got[:n/16] {
				if old := ringer.Swap(&bell{g.handle, uint32(g.whose)}); old != nil {
					windows.CloseHandle(old.handle)
				}
			}
		}
	}()

	r := (*record)(unsafe.Add(memory.address, memory.registers))
	go keepPace(func() {
		now := *r
		now.generation = atomic.LoadUint32(&r.generation)
		next, ring, ok := played(now, period*sample, memory.registers)
		if !ok || atomic.LoadUint32(&r.generation) != now.generation { // (nobody plays, or somebody else since just now)
			return
		}
		atomic.StoreUint32(&r.position, next)
		if b := ringer.Load(); ring && b != nil && b.generation>>1 == now.generation>>1 {
			windows.SetEvent(b.handle)
		}
	})
	fmt.Println("READY")
	io.Copy(io.Discard, os.Stdin) // until WinLink closes it, or is gone itself
	return nil
}

// keepPace calls tick every 10 ms, as steadily as Windows lets a program: also while a game takes all it can get.
func keepPace(tick func()) {
	runtime.LockOSThread()
	throttling := struct{ version, which, on uint32 }{1, 1 | 4, 0} // (no window: Windows would save power here)
	setProcess.Call(uintptr(windows.CurrentProcess()), 4, uintptr(unsafe.Pointer(&throttling)), unsafe.Sizeof(throttling))
	var index uint32
	task, _ := windows.UTF16PtrFromString("Pro Audio")
	audioThreads.Call(uintptr(unsafe.Pointer(task)), uintptr(unsafe.Pointer(&index)))

	const exact, everything = 2, 0x1F0003
	timer, _, _ := createTimer.Call(0, 0, exact, everything)
	if timer == 0 {
		timer, _, _ = createTimer.Call(0, 0, 0, everything)
	}
	var second int64
	frequency.Call(uintptr(unsafe.Pointer(&second)))
	now := func() (t int64) { counter.Call(uintptr(unsafe.Pointer(&t))); return }

	start, n := now(), int64(0)
	for {
		n++
		wait := start + n*period*second/rate - now()
		if wait < -second/2 { // the PC has slept
			start, n, wait = now(), 0, 0
		}
		wait = max(wait, second/500) // behind: in quick steps, but one by one, or the program that plays loses its place
		due := -(wait * 10_000_000 / second)
		setTimer.Call(timer, uintptr(unsafe.Pointer(&due)), 0, 0, 0, 0)
		windows.WaitForSingleObject(windows.Handle(timer), 1000)
		tick()
	}
}

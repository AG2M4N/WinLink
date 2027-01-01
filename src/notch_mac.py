"""
WinLink in the notch (macOS).

A borderless panel sits exactly over the camera notch, black on black, so it's invisible until it has something to show:

  - Drag files onto it and it opens into a tray with a card per connected device (plus "All devices" when there are
    several): drop on a card to send there. A drop anywhere else does nothing.
  - A device that wants to pair: its code, with Allow and Decline.
  - Files on the move: what, where and how far. After a moment that shrinks to two ears beside the notch with the
    percentage, until everything's there; with the pointer on it, it opens again.
  - What WinLink has to say while its window isn't in front.

Clicking it opens WinLink. On Macs without a notch it's a slim pill at the top-centre of the menu bar.

Everything is drawn by hand on a timer (springs for the shape, fades for the contents), in the colours and with the
drawings of the window (webui/index.html), so it also moves while a drag is in progress, when ordinary delayed calls
don't run.
"""

import math
import time
from contextlib import contextmanager

import objc
from AppKit import (
    NSAffineTransform,
    NSApplicationDidChangeScreenParametersNotification,
    NSAttributedString,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSCompositingOperationSourceOver,
    NSEvent,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSGraphicsContext,
    NSHapticFeedbackManager,
    NSImage,
    NSKernAttributeName,
    NSMakeRect,
    NSMutableParagraphStyle,
    NSPanel,
    NSParagraphStyleAttributeName,
    NSPasteboardTypeFileURL,
    NSPasteboardURLReadingFileURLsOnlyKey,
    NSScreen,
    NSShadow,
    NSStatusBar,
    NSTrackingArea,
    NSView,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorIgnoresCycle,
    NSWindowCollectionBehaviorStationary,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
    NSWorkspace,
    NSZeroRect,
)
from Foundation import NSURL, NSNotificationCenter, NSRunLoop, NSRunLoopCommonModes, NSTimer
from PyObjCTools import AppHelper
from Quartz import CGContextBeginTransparencyLayer, CGContextEndTransparencyLayer, CGContextSetAlpha

DRAG_NONE, DRAG_COPY = 0, 1
MENU_LEVEL = 24                     # NSMainMenuWindowLevel
MARGIN = 30                         # room around the shape for the spring's overshoot and the shadow
LIP = 9                             # the little outward curves where the shape meets the top edge
RADIUS = 24                         # its bottom corners
PAD = 12                            # around the blocks inside it
EAR = 48                            # beside the notch, while files are on the move
WIDE = 412                          # the shape's width for a request, transfers and messages
ASK_H, MOVE_H, GAP = 138, 66, 8
CARD_W, CARD_H, CARD_GAP, CARD_MIN = 128, 106, 9, 74
SHOWN = 3                           # transfers in full; more are counted
ASK_OPEN, MOVE_OPEN, DONE_OPEN, PAIRED_OPEN = 16.0, 2.8, 3.6, 2.4      # seconds something stays open by itself
CONNECT = 12.0                      # how long an allowed device may take to connect
LEFT = 0.35                         # and after the pointer left it
GONE = 0.3                          # a transfer fades out this long
TOO_SOON = 0.5                      # a click this soon after it opened was meant for what was there before

# springs: (stiffness, damping). Opening overshoots a touch; closing settles without a bounce.
OPEN_SPRING = (290.0, 25.0)
CLOSE_SPRING = (400.0, 41.0)

# the colours of the window (webui/index.html)
INK, WHITE, BLACK = (14, 14, 14), (255, 255, 255), (0, 0, 0)
TEXT_2 = (168, 168, 168)
YELLOW, INDIGO, VIOLET, PURPLE, PLUM = (247, 235, 103), (86, 79, 214), (45, 28, 153), (125, 89, 188), (82, 55, 134)
GREEN, PINK, MINT, OLIVE, RUST = (113, 163, 120), (213, 129, 152), (237, 248, 241), (101, 109, 57), (112, 61, 50)
LIGHT = (YELLOW, GREEN, PINK, MINT)                   # these take black text
TONES = {"windows": (INDIGO, VIOLET), "mac": (PURPLE, PLUM), "linux": (RUST, OLIVE), "android": (GREEN, OLIVE), "ios": (PINK, RUST),
         "all": (YELLOW, YELLOW)}
KINDS = {"mac": "Mac", "windows": "Windows PC", "linux": "Linux", "android": "Android", "ios": "iPhone"}


def col(c, a=1.0):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(c[0] / 255, c[1] / 255, c[2] / 255, a)


def mix(c1, c2, t):
    return tuple(a + (b - a) * t for a, b in zip(c1, c2))


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def ease(t):
    """Quick off, slow to stop."""
    return 1 - (1 - clamp(t)) ** 3


def back(t):
    """A little too far, then back."""
    t = clamp(t) - 1
    return 1 + 2.2 * t ** 3 + 1.2 * t ** 2


def notch_geometry():
    """(screen, notch rect in screen coordinates, has_notch)."""
    for screen in NSScreen.screens():
        top = screen.safeAreaInsets().top if hasattr(screen, "safeAreaInsets") else 0
        if top > 0:
            f = screen.frame()
            left, right = screen.auxiliaryTopLeftArea(), screen.auxiliaryTopRightArea()
            x = f.origin.x + left.size.width
            w = f.size.width - left.size.width - right.size.width
            return screen, NSMakeRect(x, f.origin.y + f.size.height - top, w, top), True
    screen = NSScreen.mainScreen()
    f = screen.frame()
    h = NSStatusBar.systemStatusBar().thickness()
    w = 160
    return screen, NSMakeRect(f.origin.x + (f.size.width - w) / 2, f.origin.y + f.size.height - h, w, h), False


# ---------------------------------------------------------------- text
_fonts = {}


def font(size, look="Medium"):
    """The window's letters: Avenir Next, New York ("serif") for headings and figures, Menlo ("mono") for codes."""
    key = (size, look)
    if key not in _fonts:
        if look == "serif":
            base = NSFont.systemFontOfSize_weight_(size, 0.1)
            d = base.fontDescriptor().fontDescriptorWithDesign_("NSCTFontUIFontDesignSerif")
            f = NSFont.fontWithDescriptor_size_(d, size) if d is not None else None
        else:
            f = NSFont.fontWithName_size_("Menlo-Bold" if look == "mono" else f"AvenirNext-{look}", size)
        _fonts[key] = f or NSFont.systemFontOfSize_weight_(size, 0.0 if look == "Medium" else 0.4)
    return _fonts[key]


def text(s, size, color, look="Medium", kern=0.0, lines=1):
    p = NSMutableParagraphStyle.alloc().init()
    p.setLineBreakMode_(4 if lines == 1 else 0)          # one line: cut with "…"; more: at words
    return NSAttributedString.alloc().initWithString_attributes_(s, {
        NSFontAttributeName: font(size, look), NSForegroundColorAttributeName: color, NSKernAttributeName: kern, NSParagraphStyleAttributeName: p})


def put(s, x, y, w, size, color, look="Medium", kern=0.0, lines=1):
    """Text from (x, y) down, at most w wide."""
    t = text(s, size, color, look, kern, lines)
    t.drawInRect_(NSMakeRect(x, y, w, math.ceil(t.size().height) * lines + 2))


def cap(s, x, y, w, color, size=9.5):
    put(s.upper(), x, y, w, size, color, "Bold", 1.2)


# ---------------------------------------------------------------- the window's drawings (index.html: iso, box, on, art)
SHADES = {"": (WHITE, (212, 212, 212), (109, 109, 109)), "y": (YELLOW, (221, 208, 90), (165, 155, 64)),
          "v": ((141, 135, 240), INDIGO, (52, 47, 146)), "k": ((58, 58, 58), (32, 32, 32), (16, 16, 16))}


def iso(x, y, z):
    return (x - y) * .866, (x + y) * .5 - z


def face(color, *points, edge=True):
    return [(color, [iso(*p) for p in points], edge)]


def box(x, y, z, w, d, h, c=""):
    top, left, right = SHADES[c]
    return (face(top, (x, y, z + h), (x + w, y, z + h), (x + w, y + d, z + h), (x, y + d, z + h))
            + face(left, (x, y + d, z + h), (x + w, y + d, z + h), (x + w, y + d, z), (x, y + d, z))
            + face(right, (x + w, y + d, z + h), (x + w, y, z + h), (x + w, y, z), (x + w, y + d, z)))


def on(side, x, y, z, *shapes):
    """Flat shapes on the top ("t") or the front ("l") of a box: (color, x, y, w, h, edge), or (None, x, y, w, color) for a line."""
    ex, ey = iso(x, y, z)

    def at(u, v):
        return (.866 * u - .866 * v + ex, .5 * u + .5 * v + ey) if side == "t" else (.866 * u + ex, .5 * u + v + ey)
    out = []
    for s in shapes:
        if s[0] is None:
            _, u, v, w, color = s
            out.append((None, [at(u, v), at(u + w, v)], color))
        else:
            color, u, v, w, h, edge = s
            out.append((color, [at(u, v), at(u + w, v), at(u + w, v + h), at(u, v + h)], edge))
    return out


_PC = ((-24, -49, 67, 93), box(16, 10, 0, 34, 24, 3, "k") + box(29, 18, 3, 8, 6, 13) + box(0, 20, 15, 66, 5, 42)
       + on("l", 0, 25, 57, (INK, 4, 4, 58, 31, True), (YELLOW, 9, 9, 27, 17, False), (None, 42, 12, 14, WHITE), (None, 42, 18, 14, WHITE),
            (None, 42, 24, 8, WHITE)))
_PHONE = ((-19, -60, 59, 92), box(-7, -7, -6, 44, 20, 6, "k") + box(0, 0, 0, 30, 4, 58)
          + on("l", 0, 4, 58, (INK, 3, 4, 24, 50, True), (YELLOW, 6, 13, 18, 9, False), (PINK, 6, 25, 18, 9, False), (None, 11, 8, 8, WHITE),
               (None, 6, 40, 18, WHITE), (None, 6, 45, 11, WHITE)))
_MAC = ((-40, -54, 108, 110), face(WHITE, (0, -10, 46), (64, -10, 46), (64, -13, 46), (0, -13, 46))
        + face((109, 109, 109), (64, 2, 4), (64, -10, 46), (64, -13, 46), (64, -1, 4))
        + face((212, 212, 212), (0, 2, 4), (64, 2, 4), (64, -10, 46), (0, -10, 46))
        + face(INK, (3.5, 1, 7.5), (60.5, 1, 7.5), (60.5, -9, 42.5), (3.5, -9, 42.5))
        + face(YELLOW, (10, -3, 21.5), (34, -3, 21.5), (34, -7.6, 37.5), (10, -7.6, 37.5), edge=False)
        + box(0, 0, 0, 64, 44, 4) + on("t", 0, 0, 4, (INK, 7, 9, 50, 17, True), (WHITE, 23, 30, 18, 9, True)))
_VIEW = (-63, -31, 114, 96)                              # three papers, each by itself so they can move
_PAPERS = (box(0, 0, 0, 56, 70, 3, "v"), box(5, 5, 18, 56, 70, 3, "y"), box(10, 10, 36, 56, 70, 3)
           + on("t", 10, 10, 39, (PINK, 8, 9, 20, 16, False), *((None, u, v, w, INK) for u, v, w in (
               (34, 11, 15), (34, 17, 15), (34, 23, 9), (8, 34, 41), (8, 41, 41), (8, 48, 41), (8, 55, 24)))))
ART = {"windows": _PC, "linux": _PC, "mac": _MAC, "android": _PHONE, "ios": _PHONE,
       "paper0": (_VIEW, _PAPERS[0]), "paper1": (_VIEW, _PAPERS[1]), "paper2": (_VIEW, _PAPERS[2]),
       "all": (_VIEW, _PAPERS[0] + _PAPERS[1] + _PAPERS[2])}
_images = {}


def art(kind):
    """A drawing as a picture that stays sharp at any size."""
    if kind not in _images:
        (vx, vy, vw, vh), shapes = ART.get(kind, _PC)

        def draw(rect):
            t = NSAffineTransform.transform()
            t.scaleBy_(rect.size.width / vw)
            t.translateXBy_yBy_(-vx, -vy)
            t.concat()
            for color, points, extra in shapes:
                p = NSBezierPath.bezierPath()
                p.moveToPoint_(points[0])
                for q in points[1:]:
                    p.lineToPoint_(q)
                if color is None:                        # a line
                    col(extra).setStroke()
                    p.setLineWidth_(1.1)
                    p.setLineCapStyle_(1)
                    p.stroke()
                    continue
                p.closePath()
                col(color).setFill()
                p.fill()
                if extra:
                    col(INK).setStroke()
                    p.setLineWidth_(1.1)
                    p.setLineJoinStyle_(1)
                    p.stroke()
            return True
        _images[kind] = NSImage.imageWithSize_flipped_drawingHandler_((vw * 2, vh * 2), True, draw)
    return _images[kind]


def draw_art(kind, x, y, height, a=1.0):
    """With its top-left corner at (x, y); returns its width."""
    i = art(kind)
    w = height * i.size().width / i.size().height
    i.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
        NSMakeRect(x, y, w, height), NSZeroRect, NSCompositingOperationSourceOver, a, True, None)
    return w


# ---------------------------------------------------------------- pieces
@contextmanager
def faded(a, within=None):
    """What's drawn inside is this visible, as one picture (and cut off at a path)."""
    ctx = NSGraphicsContext.currentContext()
    ctx.saveGraphicsState()
    if within is not None:
        within.addClip()
    CGContextSetAlpha(ctx.CGContext(), a)
    CGContextBeginTransparencyLayer(ctx.CGContext(), None)
    try:
        yield
    finally:
        CGContextEndTransparencyLayer(ctx.CGContext())
        ctx.restoreGraphicsState()


def fill(r, c, a=1.0):
    col(c, a).setFill()
    NSBezierPath.fillRect_(r)


def block(r, color, a=1.0):
    """A flat colour with the window's faint grid, fading out to the left."""
    fill(r, color, a)
    x, y, w, h = r.origin.x, r.origin.y, r.size.width, r.size.height
    c, k = (BLACK, .10) if color in LIGHT else (WHITE, .12)
    u = 22
    while u < w:
        fill(NSMakeRect(x + u, y, 1, h), c, k * (u / w) ** 1.6)
        u += 22
    v = 22
    while v < h:                                         # (in steps: a rectangle has one colour)
        for i in range(4, 10):
            fill(NSMakeRect(x + w * i / 10, y + v, w / 10, 1), c, k * (i / 10) ** 1.6)
        v += 22


def line(points, color, width=2.0, a=1.0):
    p = NSBezierPath.bezierPath()
    p.moveToPoint_(points[0])
    for q in points[1:]:
        p.lineToPoint_(q)
    col(color, a).setStroke()
    p.setLineWidth_(width)
    p.setLineCapStyle_(1)
    p.setLineJoinStyle_(1)
    p.stroke()


def arrow(cx, cy, size, up, color, width=2.0):
    k = size / 2 * (1 if up else -1)
    line([(cx, cy + k), (cx, cy - k)], color, width)
    line([(cx - size * .38, cy - k * .2), (cx, cy - k), (cx + size * .38, cy - k * .2)], color, width)


def tick(cx, cy, r, color, t=1.0, width=2.4):
    """A tick that draws itself: t from 0 to 1."""
    a, b, c = (cx - r * .8, cy + r * .05), (cx - r * .22, cy + r * .6), (cx + r * .85, cy - r * .6)
    if t <= 0:
        return
    if t < .35:
        line([a, mix(a, b, t / .35)], color, width)
    else:
        line([a, b, mix(b, c, min(1, (t - .35) / .65))], color, width)


def cross(cx, cy, r, color, width=2.0):
    line([(cx - r, cy - r), (cx + r, cy + r)], color, width)
    line([(cx + r, cy - r), (cx - r, cy + r)], color, width)


def button(r, label, glow, down, outline=False):
    """The window's: a black one on a solid edge it sinks into when pressed, or only an outline."""
    x, y, w, h = r.origin.x, r.origin.y, r.size.width, r.size.height
    if outline:
        if glow > 0.01:
            fill(r, INK, .12 * glow)
        col(INK).setStroke()
        p = NSBezierPath.bezierPathWithRect_(NSMakeRect(x + .75, y + .75, w - 1.5, h - 1.5))
        p.setLineWidth_(1.5)
        p.stroke()
        c = INK
    else:
        if not down:
            for i in (3, 2, 1):
                fill(NSMakeRect(x + i, y + i, w, h), BLACK, .16)
        else:
            x, y = x + 2, y + 2
        fill(NSMakeRect(x, y, w, h), mix(INK, (54, 54, 54), glow))
        c = WHITE
    t = text(label, 12, col(c), "DemiBold")
    s = t.size()
    t.drawAtPoint_((x + (w - s.width) / 2, y + (h - s.height) / 2))


def inside(p, r, slack=0.0):
    return r.origin.x - slack <= p.x <= r.origin.x + r.size.width + slack and r.origin.y - slack <= p.y <= r.origin.y + r.size.height + slack


def items(n):
    return f"{n} item{'s' if n != 1 else ''}"


class NotchView(NSView):
    def initWithOwner_(self, owner):
        self = objc.super(NotchView, self).init()
        if self is None:
            return None
        self.owner = owner
        n = owner.notch.size
        self.w, self.h, self.vw, self.vh = n.width, n.height, 0.0, 0.0      # the shape now, and its speed
        self.mode = None                                 # what it shows: tray, ask, moves, note, peek; None: the notch
        self.since = {}                                  # mode -> when it began
        self.fades = {}                                  # mode -> how visible its contents are (two at once while changing)
        self.hover = None                                # the card or button under the pointer
        self.glow = {}                                   # card or button -> how lit it is, 0..1
        self.down, self.early = None, False              # the button being pressed; pressed too soon to count
        self.acted = 0.0                                 # when one was last clicked
        self.ears = None                                 # what the two ears last said
        self.pointer_in, self.left_at = False, 0.0       # the pointer is on the shape; when it went
        self.drag_count = 0
        self.dragging = False
        self.timer, self.rate, self.last = None, 0, 0.0
        self.goal, self.said = None, None                # the size it's going to; what the ears say
        self.calm = bool(NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
        self.registerForDraggedTypes_([NSPasteboardTypeFileURL])
        # mouseEnteredAndExited | mouseMoved | activeAlways | inVisibleRect
        self.addTrackingArea_(NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(NSZeroRect, 0x01 | 0x02 | 0x80 | 0x200, self, None))
        return self

    def isFlipped(self):
        return True                # lay out top-down

    def acceptsFirstMouse_(self, event):
        return True

    # ---- layout: where everything is once the shape has its size (the middle of the view is the middle of the notch)
    @objc.python_method
    def size_for(self, mode):
        n = self.owner.notch.size
        if mode == "peek":
            return n.width + 2 * EAR, n.height
        if mode == "ask":
            return WIDE, n.height + PAD + ASK_H + PAD
        if mode == "moves":
            rows, more = self.owner.rows()
            return WIDE, n.height + PAD + max(1, len(rows)) * (MOVE_H + GAP) - GAP + (20 if more else 0) + PAD
        if mode == "note":
            return WIDE, n.height + PAD + self.note_height() + PAD
        if mode == "tray":
            cards = self.owner.targets()
            most = self.owner.screen.frame().size.width - 2 * MARGIN - 40
            return min(most, max(360, len(cards) * (CARD_W + CARD_GAP) - CARD_GAP + 2 * (PAD + 4))), n.height + 40 + CARD_H + 20
        return n.width, n.height

    @objc.python_method
    def note_height(self):
        t = text(self.owner.noted, 13, col(INK), "DemiBold", lines=3)
        h = t.boundingRectWithSize_options_((WIDE - 2 * PAD - 62, 200), 1).size.height       # (measured line by line)
        return max(50, min(3 * 18, h) + 28)

    @objc.python_method
    def left_of(self, mode):
        return (self.bounds().size.width - self.size_for(mode)[0]) / 2

    @objc.python_method
    def cards(self):
        """The devices files can be dropped on: [(rect, (id, name, kind), colour)]."""
        targets = self.owner.targets()
        if not targets:
            return []
        w = self.size_for("tray")[0]
        room = w - 2 * (PAD + 4) - CARD_GAP * (len(targets) - 1)
        each = max(CARD_MIN, room / len(targets))
        x, y = self.left_of("tray") + PAD + 4, self.owner.notch.size.height + 40
        out, seen = [], {}
        for t in targets:
            tid, name, kind = t[0], t[1], (t[2] if len(t) > 2 else "windows")
            tones = TONES.get(kind, TONES["windows"])
            out.append((NSMakeRect(x, y, each, CARD_H), (tid, name, kind), tones[seen.get(kind, 0) % 2]))
            seen[kind] = seen.get(kind, 0) + 1
            x += each + CARD_GAP
        return out

    @objc.python_method
    def ask_block(self):
        return NSMakeRect(self.left_of("ask") + PAD, self.owner.notch.size.height + PAD, WIDE - 2 * PAD, ASK_H)

    @objc.python_method
    def move_rows(self, leaving=False):
        x, y = self.left_of("moves") + PAD, self.owner.notch.size.height + PAD
        return [(NSMakeRect(x, y + m["at"] * (MOVE_H + GAP), WIDE - 2 * PAD, MOVE_H), m) for m in (self.owner.left if leaving else self.owner.rows()[0])]

    @objc.python_method
    def buttons(self, fading=None):
        """What can be clicked now: [(rect, (what, id), label)]. fading: what those contents had, to draw them on their way out."""
        mode, ask = fading or self.mode, self.owner.ask or (self.owner.asked if fading else None)
        out = [(self.mini_rect(mode), ("mini", ""), "")] if mode in ("ask", "moves", "note") and not fading else []
        if mode == "ask" and ask and not self.owner.allowed_at:
            r = self.ask_block()
            x, y = r.origin.x + 94, r.origin.y + ASK_H - 43
            return [(NSMakeRect(x, y, 92, 29), ("allow", ask["id"]), "Allow  →"),
                    (NSMakeRect(x + 103, y, 80, 29), ("decline", ask["id"]), "Decline")] + out
        if mode == "moves":
            for r, m in self.move_rows() + (self.move_rows(leaving=True) if fading else []):
                right, mid = r.origin.x + r.size.width - 12, r.origin.y + MOVE_H / 2
                if m["state"] == "active":
                    if self.pointer_in:
                        out.append((NSMakeRect(right - 28, mid - 14, 28, 28), ("cancel", m["key"]), ""))
                elif m["state"] == "done" and m["here"]:
                    out.append((NSMakeRect(right - 62, mid - 15, 58, 28), ("show", m["key"]), "Show"))
        return out

    @objc.python_method
    def mini_rect(self, mode):
        """The button that minimises it: beside the notch, at the right."""
        return NSMakeRect(self.left_of(mode) + self.size_for(mode)[0] - 42, self.owner.notch.size.height / 2 - 10, 30, 20)

    # ---- what it shows, and the timer that gets it there
    @objc.python_method
    def show(self, mode):
        now = time.monotonic()
        if mode != self.mode:
            self.mode = mode
            self.hover = self.down = None
            if mode:
                self.since[mode] = now
        self.owner.fit_frame()
        self.run()

    @objc.python_method
    def run(self, rate=60):
        if self.timer is not None:
            if self.rate >= rate:
                return
            self.timer.invalidate()
        else:
            self.last = time.monotonic()
        self.rate = rate
        self.timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(1 / rate, self, "tick:", None, True)
        NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer, NSRunLoopCommonModes)      # keeps running mid-drag

    @objc.python_method
    def rest(self, rate=0):
        """Nothing moves any more: slower, or not at all."""
        if self.timer is not None and rate != self.rate:
            self.timer.invalidate()
            self.timer = None
            if rate:
                self.run(rate)

    def tick_(self, _timer):
        now = time.monotonic()
        dt, self.last = clamp(now - self.last, .001, .05), now
        self.owner.tick(now)
        tw, th = self.size_for(self.mode)
        if (tw, th) != self.goal:                        # (another transfer, a longer message)
            self.goal = (tw, th)
            self.owner.fit_frame()
        was = self.w, self.h
        k, c = OPEN_SPRING if self.mode else CLOSE_SPRING
        for _ in range(4):                     # a few small steps keep the springs stable
            h = dt / 4
            self.vw += (k * (tw - self.w) - c * self.vw) * h
            self.vh += (k * .82 * (th - self.h) - c * .92 * self.vh) * h          # (the height follows the width a little later)
            self.w += self.vw * h
            self.h += self.vh * h
        n = self.owner.notch.size
        if self.calm:
            self.w, self.h, self.vw, self.vh = tw, th, 0.0, 0.0
        self.w, self.h = max(self.w, n.width), max(self.h, n.height)
        if self.pointer_in and (self.w < was[0] or self.h < was[1]):
            self.shrank(now)
        moving = abs(tw - self.w) + abs(th - self.h) > .3 or abs(self.vw) + abs(self.vh) > 4
        # contents come once there's most of the room they need, and go before it closes
        room = min((self.w - n.width) / max(1, tw - n.width), (self.h - n.height) / (th - n.height) if th > n.height else 1)
        for m in list(self.fades) + ([self.mode] if self.mode and self.mode not in self.fades else []):
            want = 1.0 if m == self.mode and room > .5 else 0.0
            f = self.fades.get(m, 0.0)
            f += (want - f) * clamp(dt * (10 if want else 18))
            self.fades[m] = f = want if abs(want - f) < .01 or self.calm else f
            moving = moving or f != want
            if not f and m != self.mode:
                del self.fades[m]
        for key in set(self.glow) | ({self.hover} if self.hover else set()):
            want = 1.0 if key == self.hover or (self.hover == "all" and self.mode == "tray") else 0.0
            g = self.glow.get(key, 0.0)
            g += (want - g) * clamp(dt * 15)
            self.glow[key] = g = want if abs(want - g) < .01 else g
            moving = moving or g != want
            if not g and key != self.hover:
                del self.glow[key]
        if moving or now - self.since.get(self.mode, 0) < 1.2 or (self.mode != "peek" and self.owner.changing()):
            self.setNeedsDisplay_(True)
            return self.run()
        self.vw = self.vh = 0.0
        self.owner.fit_frame(settled=True)
        if self.mode == "peek":                          # there can be for hours: only draw when there's something to see
            said = (int(self.owner.overall() * 100 + .5), self.owner.ask is None)
            hop = self.hopping(now - self.since["peek"])
            if hop or said != self.said:
                self.said = said
                self.setNeedsDisplay_(True)
            return self.rest(30 if hop else 4)
        self.setNeedsDisplay_(True)
        self.rest({"moves": 30 if self.owner.busy() else 0, "ask": 20, "tray": 20}.get(self.mode, 0))

    @objc.python_method
    def hopping(self, t):
        """The ears move a little now and then, not all the time."""
        return not self.calm and t % 5 < .7

    # ---- drawing
    def drawRect_(self, _rect):
        n = self.owner.notch.size
        W, w, h = self.bounds().size.width, self.w, self.h
        q = clamp((h - n.height) / 60)
        small = min(9.0, n.height / 2)
        r = min(small + (RADIUS - small) * q, h / 2, w / 2)
        e = LIP * clamp((w - n.width) / 30)
        x0, x1 = (W - w) / 2, (W + w) / 2
        path = NSBezierPath.bezierPath()
        path.moveToPoint_((x0 - e, 0))
        path.curveToPoint_controlPoint1_controlPoint2_((x0, e), (x0 - e * .35, 0), (x0, e * .35))
        path.lineToPoint_((x0, h - r))
        path.curveToPoint_controlPoint1_controlPoint2_((x0 + r, h), (x0, h - r * .45), (x0 + r * .45, h))
        path.lineToPoint_((x1 - r, h))
        path.curveToPoint_controlPoint1_controlPoint2_((x1, h - r), (x1 - r * .45, h), (x1, h - r * .45))
        path.lineToPoint_((x1, e))
        path.curveToPoint_controlPoint1_controlPoint2_((x1 + e, 0), (x1, e * .35), (x1 + e * .35, 0))
        path.closePath()
        ctx = NSGraphicsContext.currentContext()
        ctx.saveGraphicsState()
        if q > .01:                                      # a soft shadow, so it lifts off the desktop
            sh = NSShadow.alloc().init()
            sh.setShadowColor_(col(BLACK, .45 * q))
            sh.setShadowBlurRadius_(20 * q)
            sh.setShadowOffset_((0, -6 * q))
            sh.set()
        col(BLACK).setFill()
        path.fill()
        ctx.restoreGraphicsState()
        now = time.monotonic()
        for mode, a in list(self.fades.items()):
            if a < .01:
                continue
            with faded(a, path):
                slide = NSAffineTransform.transform()    # contents come down into place as they fade in
                slide.translateXBy_yBy_(0, 0 if self.calm else (1 - ease(a)) * -9)
                slide.concat()
                getattr(self, "draw_" + mode)(now - self.since.get(mode, now))
                if mode in ("ask", "moves", "note"):
                    r, g = self.mini_rect(mode), self.glow.get(("mini", ""), 0.0)
                    fill(r, WHITE, .16 * g)
                    fill(NSMakeRect(r.origin.x + 9, r.origin.y + 9, 12, 2), mix(TEXT_2, WHITE, g))

    @objc.python_method
    def draw_tray(self, t):
        x, w, y = self.left_of("tray") + PAD + 4, self.size_for("tray")[0] - 2 * (PAD + 4), self.owner.notch.size.height
        cards = self.cards()
        if not cards:
            draw_art("mac", x + w / 2 - 190 / 2 - 60, y + 42, 78, .5)
            put("no devices yet", x + w / 2 - 60, y + 54, 220, 21, col(WHITE), "serif")
            put("Open WinLink to connect one", x + w / 2 - 59, y + 84, 220, 12, col(TEXT_2))
            return
        put("send to" if len(cards) > 1 else "drop to send to", x, y + 7, 200, 20, col(WHITE), "serif")
        if self.drag_count:
            s = text(items(self.drag_count), 12, col(WHITE), "DemiBold")
            sw = s.size().width
            fill(NSMakeRect(x + w - sw - 18, y + 10, sw + 18, 20), (36, 36, 36))
            s.drawAtPoint_((x + w - sw - 9, y + 20 - s.size().height / 2))
        most = max(self.glow.values(), default=0.0)
        for i, (r, (tid, name, kind), tone) in enumerate(cards):
            g = max(self.glow.get(tid, 0.0), self.glow.get("all", 0.0))
            come = 1.0 if self.calm else back((t - .05 - i * .05) / .42)
            dim = 1 - .55 * most * (1 - g)                # the others step back
            lift = 5 * g
            cx, cy = r.origin.x - lift, r.origin.y - lift + (1 - come) * 22
            for s in range(int(round(lift)) + 2 if g > .02 else 0, 0, -1):         # on a solid edge, as in the window
                fill(NSMakeRect(cx + s, cy + s, r.size.width, CARD_H), mix(tone, BLACK, .5))
            rr = NSMakeRect(cx, cy, r.size.width, CARD_H)
            block(rr, tone, dim)
            light = tone in LIGHT
            wide = r.size.width > 96
            ctx = NSGraphicsContext.currentContext()
            ctx.saveGraphicsState()
            NSBezierPath.clipRect_(rr)
            tall = 54 if kind != "mac" else 58
            view = ART.get(kind, _PC)[0]
            draw_art(kind, cx + r.size.width - tall * view[2] / view[3] - 9, cy + CARD_H - tall - 6 - 4 * g, tall, dim * (1 if wide else .5))
            ctx.restoreGraphicsState()
            cap("everyone" if kind == "all" else KINDS.get(kind, "Computer"), cx + 11, cy + 10, r.size.width - 16, col(INK if light else YELLOW, (.62 if light else 1) * dim), 8.5)
            put(name, cx + 11, cy + 22, r.size.width - 18, 13.5, col(INK if light else WHITE, dim), "Bold")

    @objc.python_method
    def draw_ask(self, t):
        ask, r = self.owner.ask or self.owner.asked, self.ask_block()
        if not ask:
            return
        x, y, w = r.origin.x, r.origin.y, r.size.width
        good = ease(self.owner.agreed(time.monotonic()))             # allowed: the block turns green
        tone = PINK if ask.get("repair") else YELLOW
        block(r, tone)
        if good > 0:
            block(NSMakeRect(x, y + ASK_H * (1 - good), w, ASK_H * good), GREEN)
        kind = ask["os"] if ask["os"] in ART else "windows"
        tall = 68 if kind == "mac" else 78
        hop = 0 if self.calm else 3 * math.sin(t * 2.2) * (1 - good)
        wide = tall * ART[kind][0][2] / ART[kind][0][3]
        draw_art(kind, x + 46 - wide / 2, y + (ASK_H - tall) / 2 + hop, tall)
        tx = x + 94
        if good > .5:
            cap("Paired", tx, y + 34, 160, col(INK, .62))
            put(ask["name"], tx, y + 47, w - 160, 19, col(INK), "Bold")
            put("It's connected to this Mac.", tx, y + 74, w - 160, 12.5, col(INK))
            tick(x + w - 42, y + ASK_H / 2, 15, INK, (good - .5) * 2, 3.4)
            return
        code = str(ask.get("code") or "")
        cap("Careful" if ask.get("repair") else "New device", tx, y + 15, 130, col(INK, .62))
        put(ask["name"], tx, y + 27, w - 94 - 14 - len(code) * 31, 19, col(INK), "Bold")
        say = ("It wants to pair again. Only allow if you reinstalled WinLink on it." if ask.get("repair")
               else "Allow it if it shows the same code." if code else "It wants to reconnect.")
        put(say, tx, y + 56, w - 94 - 14, 12, col(INK), lines=2 if ask.get("repair") else 1)
        for i, digit in enumerate(code):                             # its code flips in, as in the window
            k = 1.0 if self.calm else back((t - .25 - i * .08) / .4)
            if k <= .02:
                continue
            dx, dy, dw, dh = x + w - 14 - (len(code) - i) * 31 + 4, y + 16, 27, 36
            fill(NSMakeRect(dx, dy + dh / 2 * (1 - k), dw, dh * k), INK)
            if k > .6:
                s = text(digit, 20, col(YELLOW), "mono")
                s.drawAtPoint_((dx + (dw - s.size().width) / 2, dy + (dh - s.size().height) / 2))
        if self.owner.allowed_at:
            put("Pairing", tx, y + ASK_H - 37, 60, 13, col(INK), "Bold")
            for i in range(3):
                fill(NSMakeRect(tx + 57 + i * 9, y + ASK_H - 29, 5, 5), INK, 1 if self.calm else .25 + .75 * max(0, math.sin(t * 7 - i * .8)))
        for br, key, label in self.buttons("ask"):
            button(br, label, self.glow.get(key, 0.0), self.down == key and self.hover == key, outline=key[0] == "decline")

    @objc.python_method
    def draw_moves(self, t):
        now = time.monotonic()
        buttons = {key: br for br, key, _ in self.buttons("moves")}
        for r, m in self.move_rows(leaving=True):
            with faded(1 - ease((now - m["gone"]) / GONE) if self.mode == "moves" else 1):
                self.draw_move(r, m, buttons, now)
        for r, m in self.move_rows():
            self.draw_move(r, m, buttons, now)
        more = self.owner.rows()[1]
        if more:
            s = text(f"and {more} more", 11, col(TEXT_2))
            s.drawAtPoint_(((self.bounds().size.width - s.size().width) / 2, self.size_for("moves")[1] - PAD - 15))

    @objc.python_method
    def draw_move(self, r, m, buttons, now):
        x, y, w = r.origin.x, r.origin.y, r.size.width
        ended, sweep = m["state"] != "active", ease(m["sweep"])
        good = m["state"] == "done"
        tone = GREEN if good else PINK
        # the block fills from the left as the file gets there, with a bright edge; once it's there the colour changes
        block(r, VIOLET)
        far = w * clamp(m["shown"])
        if far > 1:
            block(NSMakeRect(x, y, far, MOVE_H), INDIGO)
            if sweep < 1:
                fill(NSMakeRect(x + far - 2, y, 2, MOVE_H), YELLOW)
        if sweep > 0:
            block(NSMakeRect(x, y, w * sweep, MOVE_H), tone)
        dark = sweep > .5
        c, c2, c3 = (INK, INK, (INK, .62)) if dark else (WHITE, (214, 211, 245), (YELLOW, 1))
        # three papers: they take off or land one after another, as long as it lasts
        for i in range(3):
            lift, a = 0.0, 1.0
            if not ended and not self.calm:
                u = (now * .55 - (2 - i if m["out"] else i) * .09) % 1
                come, go = ease(u / .28), ease((u - .68) / .32)
                lift, a = (9 * (1 - come) - 20 * go if m["out"] else 9 * go - 20 * (1 - come)), come * (1 - go)
            draw_art(f"paper{i}", x + 10, y + 9 + lift, 48, a)
        tx, tw = x + 76, w - 76 - 78
        peer = m["peer"]
        cap((f"Sent to {peer}" if m["out"] else f"From {peer}") if good else "Didn't get there" if m["state"] == "failed"
            else "Cancelled" if ended else f"Sending to {peer}" if m["out"] else f"Receiving from {peer}", tx, y + 10, tw + 20, col(*c3))
        put(m["name"], tx, y + 21, tw, 14, col(c), "Bold")
        put(m["detail"], tx, y + 42, tw + (30 if ended else 0), 11, col(c2))
        right, mid = x + w - 12, y + MOVE_H / 2
        if not ended:
            key = ("cancel", m["key"])
            if key in buttons:                       # the pointer is on it: it can be stopped
                g = self.glow.get(key, 0.0)
                fill(buttons[key], WHITE, .14 + .2 * g)
                cross(right - 14, mid, 4.5, WHITE, 1.8)
            else:
                s = text(f"{int(m['shown'] * 100 + .5)}%", 25, col(WHITE), "serif")
                s.drawAtPoint_((right - s.size().width, mid - s.size().height / 2))
        elif ("show", m["key"]) in buttons and dark:
            key = ("show", m["key"])
            button(buttons[key], "Show", self.glow.get(key, 0.0), self.down == key and self.hover == key)
        elif dark and good:
            tick(right - 16, mid, 12, INK, (sweep - .5) * 2, 3)
        elif dark:
            cross(right - 14, mid, 6, INK, 2.6)

    @objc.python_method
    def draw_note(self, t):
        h = self.note_height()
        x, y, w = self.left_of("note") + PAD, self.owner.notch.size.height + PAD, WIDE - 2 * PAD
        block(NSMakeRect(x, y, w, h), MINT)
        k = 1.0 if self.calm else back(t / .5)
        cy = y + h / 2
        for dx, c in ((-5.5 * k, INK), (5.5 * k, INK)):              # WinLink's two rings
            ring = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x + 28 + dx - 9, cy - 9, 18, 18))
            ring.setLineWidth_(3)
            col(c).setStroke()
            ring.stroke()
        s = text(self.owner.noted, 13, col(INK), "DemiBold", lines=3)
        box_ = s.boundingRectWithSize_options_((w - 62, 200), 1).size
        s.drawWithRect_options_(NSMakeRect(x + 54, cy - min(54, box_.height) / 2, w - 62, min(54, box_.height) + 1), 1 | 32)

    @objc.python_method
    def draw_peek(self, t):
        """Two ears beside the notch: what's going on, and how far it is."""
        n = self.owner.notch.size
        mid, W = n.height / 2, self.bounds().size.width
        lx, rx = (W - n.width) / 2 - EAR / 2, (W + n.width) / 2 + EAR / 2
        if self.mode == "peek" or self.ears is None:
            self.ears = self.owner.ask, self.owner.outwards(), self.owner.overall(), self.owner.outcome()
        ask, out, far, over = self.ears
        s = 19
        if ask:
            fill(NSMakeRect(lx - s / 2, mid - s / 2, s, s), YELLOW, .6 + .4 * math.cos(t % 5 / .7 * 2 * math.pi) if self.hopping(t) else 1)
            q = text("?", 13, col(INK), "Heavy")
            q.drawAtPoint_((lx - q.size().width / 2, mid - q.size().height / 2))
            c = text(str(ask.get("code") or ""), 12, col(YELLOW), "mono")
        elif over:                                       # (minimised, and it has ended)
            tone = GREEN if over == "done" else PINK
            fill(NSMakeRect(lx - s / 2, mid - s / 2, s, s), tone)
            if over == "done":
                tick(lx, mid, 7, INK, 1, 2.2)
            else:
                cross(lx, mid, 4, INK, 2.2)
            c = text("there" if over == "done" else "ended", 11, col(tone), "Bold")
        else:
            fill(NSMakeRect(lx - s / 2, mid - s / 2, s, s), YELLOW)
            ctx = NSGraphicsContext.currentContext()
            ctx.saveGraphicsState()
            NSBezierPath.clipRect_(NSMakeRect(lx - s / 2, mid - s / 2, s, s))
            u = t % 5 / .7                               # out at one side, in again at the other
            slip = ((ease(u / .5) if u < .5 else ease((u - .5) / .5) - 1) if self.hopping(t) else 0) * s * (-1 if out else 1)
            arrow(lx, mid + slip, 10, out, INK, 2)
            ctx.restoreGraphicsState()
            c = text(f"{int(far * 100 + .5)}%", 12, col(WHITE), "Bold")
        c.drawAtPoint_((rx - c.size().width / 2, mid - c.size().height / 2))

    # ---- the pointer
    @objc.python_method
    def _at(self, event):
        return self.convertPoint_fromView_(event.locationInWindow(), None)

    @objc.python_method
    def _on_shape(self, p):
        return abs(p.x - self.bounds().size.width / 2) <= self.w / 2 and 0 <= p.y <= self.h

    @objc.python_method
    def shrank(self, now):
        """Away from under the pointer, maybe: no event says so then."""
        at, n = self.owner.pointer(), self.owner.notch
        if abs(at.x - n.origin.x - n.size.width / 2) > self.w / 2 + 1 or n.origin.y + n.size.height - at.y > self.h + 1:
            self.pointer_in, self.left_at, self.hover = False, now, None
            self.owner.decide()

    @objc.python_method
    def _point(self, p):
        was, self.pointer_in = self.pointer_in, self._on_shape(p)
        if was and not self.pointer_in:
            self.left_at = time.monotonic()
        over = next((key for r, key, _ in self.buttons() if inside(p, r, 2)), None)
        if over != self.hover and not self.dragging:
            self.hover = over
            self.run()
        if was != self.pointer_in:
            self.owner.decide()

    def mouseEntered_(self, event):
        self._point(self._at(event))

    def mouseMoved_(self, event):
        self._point(self._at(event))

    def mouseExited_(self, _event):
        if self.pointer_in:
            self.pointer_in, self.left_at, self.hover = False, time.monotonic(), None
            self.run()
            self.owner.decide()

    def mouseDown_(self, event):
        p = self._at(event)
        self._point(p)
        now = time.monotonic()                           # (a double click isn't for what came in place of the first's)
        self.down = self.hover if now - max(self.acted, self.since.get(self.mode, 0)) > TOO_SOON else None
        self.early = (self.hover is not None and self.down is None) or now - self.acted < TOO_SOON
        self.run()

    def mouseDragged_(self, event):
        self._point(self._at(event))

    def mouseUp_(self, event):
        p = self._at(event)
        down, self.down = self.down, None
        self._point(p)
        self.run()
        if down is not None:
            if down == self.hover:
                self.acted = time.monotonic()
                self.owner.act(*down)
        elif self.owner.mini:
            if not self.early and self._on_shape(p):
                self.owner.grow()
        elif not self.early and self._on_shape(p):
            self.owner.on_click("files" if self.mode in ("moves", "peek") and not self.owner.ask else "devices" if self.mode in ("ask", "peek") else None)

    # ---- drag and drop
    def draggingEntered_(self, info):
        found = info.draggingPasteboard().pasteboardItems()
        self.drag_count = len(found) if found else 0
        self.dragging = True
        self.owner.note = None
        self.glow.clear()
        self.owner.decide()
        return self.draggingUpdated_(info)

    def draggingUpdated_(self, info):
        p = self.convertPoint_fromView_(info.draggingLocation(), None)
        over = next((t[0] for r, t, _ in self.cards() if inside(p, r, 2)), None) if self.mode == "tray" else None
        if over != self.hover:
            self.hover = over
            if over:                                     # a light tap under the finger, on trackpads that can
                NSHapticFeedbackManager.defaultPerformer().performFeedbackPattern_performanceTime_(1, 1)
            self.run()
        return DRAG_COPY if over else DRAG_NONE

    def draggingExited_(self, _info):
        self.hover = None
        self.dragging, self.left_at = False, time.monotonic()
        self.owner.decide(after=LEFT / 2)

    def draggingEnded_(self, _info):                     # (let go somewhere else, or cancelled)
        if self.dragging:
            self.draggingExited_(_info)

    def prepareForDragOperation_(self, _info):
        return self.hover is not None

    def performDragOperation_(self, info):
        target = self.hover
        urls = info.draggingPasteboard().readObjectsForClasses_options_([NSURL], {NSPasteboardURLReadingFileURLsOnlyKey: True}) or []
        self.hover, self.dragging = None, False
        return self.owner.dropped([str(u.path()) for u in urls], target)

    def wake_(self, _timer):
        self.owner.timer = None
        self.owner.decide()

    def screensChanged_(self, _note):
        self.owner.find_notch()


class Notch:
    """Create on the main thread.
    targets() -> [(id, name, os)]: where files can be dropped; on_drop(paths, id) -> bool; on_click(page or None) opens WinLink;
    live() -> what's going on: {"asks": [{id, name, os, code, repair}], "moves": [{key, out, name, peer, frac, state, detail, here}]}
      (out: it leaves this Mac; here: it can be shown in Finder);
    act(what, id): "allow" or "decline" a device, "cancel" a transfer or "show" what came."""

    def __init__(self, targets, on_drop, on_click, live, act):
        self.targets, self.on_drop, self.on_click, self.live, self._act = targets, on_drop, on_click, live, act
        self.screen, self.notch, self.has_notch = notch_geometry()
        self.ask, self.asked, self.ask_until = None, None, 0.0       # the device asking now; the last one
        self.allowed_at = self.yes_at = 0.0                          # when that was allowed, and when it was connected
        self.answered = None                                         # (id, code) of the last one answered
        self.mini, self.mini_ask = False, None                       # minimised to the ears; the device that was asking then
        self.pointer = NSEvent.mouseLocation                         # where the pointer is on the screen
        self.moves, self.moves_until = {}, 0.0                       # key -> a transfer and how it's drawn
        self.order, self.left, self.over = [], [], set()             # their keys from top to bottom; those fading out; keys of those shown to the end
        self.note, self.noted, self.note_until = None, "", 0.0       # a message; the last one
        self.started, self.polled, self.timer, self.closed = time.monotonic(), 0.0, None, False
        style = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel
        self.panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(self.notch, style, NSBackingStoreBuffered, False)
        self.panel.setLevel_(MENU_LEVEL + 3)
        self.panel.setOpaque_(False)
        self.panel.setBackgroundColor_(NSColor.clearColor())
        self.panel.setHasShadow_(False)
        self.panel.setHidesOnDeactivate_(False)
        self.panel.setMovable_(False)
        self.panel.setAcceptsMouseMovedEvents_(True)
        self.panel.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary
                                          | NSWindowCollectionBehaviorFullScreenAuxiliary | NSWindowCollectionBehaviorIgnoresCycle)
        self.view = NotchView.alloc().initWithOwner_(self)
        self.panel.setContentView_(self.view)
        self.panel.setFrame_display_(self.notch, True)
        self.panel.orderFrontRegardless()
        NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self.view, "screensChanged:", NSApplicationDidChangeScreenParametersNotification, None)
        self.sync()

    def find_notch(self):
        """A screen came or went, or the lid closed."""
        self.screen, self.notch, self.has_notch = notch_geometry()
        self.view.w, self.view.h = self.notch.size.width, self.notch.size.height
        self.decide()

    # ---- what's going on
    def sync(self):
        """Look again at what there is to show (when something happened, and a few times a second while files move)."""
        now = self.polled = time.monotonic()
        news = self.live()
        asks = [a for a in news["asks"] if (a["id"], a["code"]) != self.answered]        # (it's gone from there in a moment)
        if len(asks) == len(news["asks"]):
            self.answered = None
        ask = asks[0] if asks and not self.pairing(now) else None                        # one after another
        if ask and (self.ask is None or (ask["id"], ask["code"]) != (self.ask["id"], self.ask["code"])):
            self.asked, self.ask_until, self.allowed_at, self.yes_at = ask, now + ASK_OPEN, 0.0, 0.0
            self.view.since["ask"] = now                 # (it comes in anew, and a click meant for the last one isn't for this one)
        self.ask = ask
        if self.allowed_at and not self.yes_at:
            if any(t[0] == self.asked["id"] for t in self.targets()):
                self.yes_at = now
            elif now > self.allowed_at + CONNECT:
                self.allowed_at = 0.0
                self.note = self.noted = f"{self.asked['name']} didn't connect. Try again from there."
                self.note_until = now + 5
        for m in news["moves"]:
            s = self.moves.get(m["key"])
            if s is None:
                if m["state"] != "active" and (m["key"] in self.over or now - self.started < 2):
                    continue                             # (it has been shown, or was over before the notch was there)
                self.over.discard(m["key"])
                s = self.moves[m["key"]] = {"shown": 0.0, "sweep": 0.0, "since": now, "ended": None, "at": None}
                self.moves_until = max(self.moves_until, now + MOVE_OPEN)
            s.update(m)
            if m["state"] != "active" and s["ended"] is None:
                s["ended"] = now
                self.moves_until = max(self.moves_until, now + DONE_OPEN)
            elif m["state"] == "active":
                s["ended"], s["sweep"] = None, 0.0
        here = {m["key"] for m in news["moves"]}
        self.over &= here
        for key in [k for k, s in self.moves.items() if k not in here or (s["ended"] and now > s["ended"] + DONE_OPEN)]:
            if not self.pointed():
                s = self.moves.pop(key)
                self.over.add(key)
                if s["at"] is not None:
                    s["gone"] = now
                    self.left.append(s)

    def pointed(self):
        """The pointer is on the transfers: none comes, goes or changes places under it, or a click would go to the wrong one."""
        return self.view.pointer_in and self.view.mode == "moves"

    def rows(self):
        """(the transfers shown, how many more): those on the move first, in the order they began."""
        if not self.pointed():
            self.order = sorted(self.moves, key=lambda k: (self.moves[k]["state"] != "active", self.moves[k]["since"]))
        keys = [k for k in self.order if k in self.moves] + [k for k in self.moves if k not in self.order]
        for i, k in enumerate(keys):
            if i >= SHOWN:
                self.moves[k]["at"] = None
            elif self.moves[k]["at"] is None:
                self.moves[k]["at"] = float(i)
        return [self.moves[k] for k in keys[:SHOWN]], max(0, len(keys) - SHOWN)

    def busy(self):
        return any(s["state"] == "active" for s in self.moves.values())

    def changing(self):
        return (bool(self.left) or 0 < self.agreed(time.monotonic()) < 1 or any(s["at"] != i for i, s in enumerate(self.rows()[0]))
                or any(abs(s["shown"] - (s["frac"] if s["state"] != "done" else 1)) > .004 or 0 < s["sweep"] < 1 for s in self.moves.values()))

    def overall(self):
        going = [s["shown"] for s in self.moves.values() if s["state"] == "active"]
        return sum(going) / len(going) if going else 1.0

    def outcome(self):
        """Nothing is asked and nothing on its way: how it ended, "done" or "failed"."""
        if self.ask or self.busy() or not self.moves:
            return ""
        return "done" if all(s["state"] == "done" for s in self.moves.values()) else "failed"

    def outwards(self):
        return next((s["out"] for s in self.rows()[0]), True)

    def agreed(self, now):
        """How far "allowed" has coloured the request, 0..1."""
        return clamp((now - self.yes_at) / .45) if self.yes_at else 0.0

    def pairing(self, now):
        """One was allowed: it's connecting, or just has."""
        return bool(self.allowed_at) and (not self.yes_at or now < self.yes_at + PAIRED_OPEN)

    # ---- what to show for it, and until when
    def wanted(self, now):
        v = self.view
        on_it = v.pointer_in or now - v.left_at < LEFT
        if v.dragging:
            return "tray"
        if self.mini:                                    # the ears are all there is, until a click or somebody new
            if self.ask and (self.ask["id"], self.ask["code"]) != self.mini_ask:
                self.mini, self.ask_until = False, now + ASK_OPEN
            elif self.ask or self.moves or self.pairing(now):
                return "peek"
            else:
                self.mini = False
        if self.pairing(now):
            return "ask"
        if self.ask and (now < self.ask_until or (on_it and v.mode in ("ask", "peek"))):
            return "ask"
        if self.moves and (now < self.moves_until or (on_it and v.mode in ("moves", "peek"))):
            return "moves"
        if self.note and (now < self.note_until or (on_it and v.mode == "note")):
            return "note"
        return "peek" if self.ask or self.busy() else None

    def decide(self, after=0.0):
        """Show what there is to show now, and look again when that's over."""
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        if self.closed:                                  # (news that was still on its way)
            return
        now = time.monotonic()
        if after:
            return self._again(after)
        self.sync()
        mode = self.wanted(now)
        if mode is None:
            self.note = None
        self.view.show(mode)
        ends = [u for u in (self.yes_at + PAIRED_OPEN if self.yes_at else self.allowed_at + CONNECT if self.allowed_at else 0, self.ask_until if self.ask else 0, self.moves_until if self.moves else 0,
                            self.note_until if self.note else 0, self.view.left_at + LEFT) if u > now]
        if ends:
            self._again(min(ends) - now + .02)

    def _again(self, delay):
        self.timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(delay, self.view, "wake:", None, False)
        NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer, NSRunLoopCommonModes)

    def tick(self, now):
        """With every step of the view's timer: progress, and a look at the news now and then."""
        if (self.moves or self.left) and now - self.polled > .12:
            self.sync()
            if self.wanted(now) != self.view.mode:
                self.decide()
        dt = clamp(now - getattr(self, "_last", now), 0, .1)
        self._last = now
        for s in self.moves.values():
            to = s["frac"] if s["state"] != "done" else 1.0
            s["shown"] += (to - s["shown"]) * clamp(dt * 7)
            if s["ended"] is not None:
                s["sweep"] = clamp(s["sweep"] + dt / .5) if not self.view.calm else 1.0
        for i, s in enumerate(self.rows()[0]):
            s["at"] = i if self.view.calm or abs(i - s["at"]) < .005 else s["at"] + (i - s["at"]) * clamp(dt * 11)
        self.left = [s for s in self.left if now < s["gone"] + GONE]

    def fit_frame(self, settled=False):
        """The window is only as big as what's drawn in it (and its shadow), so it's never in the way of the menu bar."""
        v, n = self.view, self.notch
        w, h = v.size_for(v.mode)
        if not settled:
            w, h = max(w, v.w), max(h, v.h)
        if v.mode is None and settled:
            frame = n
        else:
            side, below = (MARGIN, MARGIN) if h > n.size.height + 1 else (LIP + 1, 0)
            w, h = w + 2 * side, h + below
            frame = NSMakeRect(n.origin.x + (n.size.width - w) / 2, n.origin.y + n.size.height - h, w, h)
        if self.panel.frame() != frame:
            self.panel.setFrame_display_(frame, True)

    # ---- what the person does
    def grow(self):
        """Minimised, and clicked: it opens again."""
        now = time.monotonic()
        self.mini, self.ask_until, self.moves_until = False, now + ASK_OPEN, now + 2 * MOVE_OPEN
        self.view.acted = now
        self.decide()

    def act(self, what, which):
        now = time.monotonic()
        if what == "mini":
            self.mini, self.mini_ask, self.note = True, self.ask and (self.ask["id"], self.ask["code"]), None
            return self.decide()
        if what == "allow":
            self.allowed_at, self.yes_at = now, 0.0
        elif what == "decline":
            self.ask_until = 0.0
        elif what == "show":
            self.moves_until = now
            self.view.pointer_in, self.view.left_at = False, 0.0
        if what in ("allow", "decline"):
            self.answered, self.ask = (which, self.asked["code"]), None
        self._act(what, which)
        self.decide()

    def dropped(self, paths, target):
        if not paths or target is None:
            self.decide()
            return False
        ok = self.on_drop(paths, target)
        if not ok:
            self.say("That couldn't be sent.", 3)
        else:                                            # the transfer shows in a moment; until then, stay open
            self.view.left_at = time.monotonic()
            self.decide(after=.25)
        return bool(ok)

    # ---- from the app (any thread)
    def refresh(self):
        """Something happened: devices, requests, transfers."""
        AppHelper.callAfter(self.decide)

    def tell(self, message, seconds=5):
        AppHelper.callAfter(self.say, message, seconds)

    def say(self, message, seconds):
        self.note = self.noted = message
        self.note_until = time.monotonic() + seconds
        self.decide()

    def close(self):
        self.closed = True
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        self.view.rest()
        NSNotificationCenter.defaultCenter().removeObserver_(self.view)
        self.panel.orderOut_(None)
        self.panel.close()

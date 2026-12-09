"""
Printers shared between devices.

A computer with a printer shares it (Settings, on by default once there is a printer); its
paired devices see the printer and can print to it. Documents are PDFs or pictures: other
computers print a file from WinLink's window (or, on a Mac, "Print with WinLink" in any app's
print dialog, under PDF); Android phones print from any app (WinLink is a print service there).

The job is one "print" connection to the computer with the printer:
  sender   -> {"printer", "name", "size", "copies"}
  receiver -> {"ok": true}  or  {"ok": false, "error": "why"}
  sender   -> the document's bytes
  receiver -> {"ok": true, "msg": "..."}  or  {"ok": false, "error": "why"}

The computer with the printer prints it with the system's own tools: CUPS (lp) on Mac and
Linux, which takes PDFs and pictures as they are; on Windows each page is drawn (pdfium for
PDFs) and sent to the printer through GDI, so no PDF app is needed.
"""

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time

log = logging.getLogger("winlink")

MAX_JOB = 300 << 20           # bytes
DPI = 300                     # pages are drawn this sharp for printers on Windows
KINDS = {b"%PDF": "pdf", b"\xff\xd8\xff": "jpeg", b"\x89PNG": "png"}


def kind_of(head):
    """"pdf", "jpeg", "png" from a file's first bytes, or None."""
    for magic, kind in KINDS.items():
        if head.startswith(magic):
            return kind
    return None


def kind_of_file(path):
    try:
        with open(path, "rb") as f:
            return kind_of(f.read(8))
    except OSError:
        return None


# ---------------------------------------------------------------- this computer's printers
def list_printers():
    """[{"name", "default"}] for this computer's printers ([] if it has none or can't tell)."""
    try:
        if sys.platform == "win32":
            return _list_windows()
        return _list_cups()
    except Exception as e:  # noqa: BLE001
        log.debug("printers: couldn't list them: %s", e)
        return []


def _list_cups():
    lpstat = shutil.which("lpstat")
    if not lpstat:
        return []
    names = subprocess.run([lpstat, "-e"], capture_output=True, text=True, timeout=10).stdout.split()
    out = subprocess.run([lpstat, "-d"], capture_output=True, text=True, timeout=10).stdout
    default = out.rsplit(":", 1)[-1].strip() if ":" in out else ""
    return [{"name": n, "default": n == default} for n in names]


def _list_windows():
    import ctypes
    from ctypes import wintypes
    winspool = ctypes.WinDLL("winspool.drv")

    class PRINTER_INFO_4(ctypes.Structure):
        _fields_ = [("pPrinterName", wintypes.LPWSTR), ("pServerName", wintypes.LPWSTR),
                    ("Attributes", wintypes.DWORD)]
    flags = 0x2 | 0x4                       # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    needed, count = wintypes.DWORD(), wintypes.DWORD()
    winspool.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(needed), ctypes.byref(count))
    if not needed.value:
        return []
    buf = ctypes.create_string_buffer(needed.value)
    if not winspool.EnumPrintersW(flags, None, 4, buf, needed, ctypes.byref(needed), ctypes.byref(count)):
        return []
    infos = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_4))
    size = wintypes.DWORD(0)
    winspool.GetDefaultPrinterW(None, ctypes.byref(size))
    dbuf = ctypes.create_unicode_buffer(max(size.value, 1))
    default = dbuf.value if winspool.GetDefaultPrinterW(dbuf, ctypes.byref(size)) else ""
    names = [infos[i].pPrinterName for i in range(count.value)]
    # Windows' own pretend printers: nothing to share
    skip = ("Microsoft Print to PDF", "Microsoft XPS Document Writer", "OneNote", "Fax")
    return [{"name": n, "default": n == default} for n in names if n and not n.startswith(skip)]


def print_file(printer, path, title, copies=1):
    """Print a PDF or picture on one of this computer's printers. Raises OSError if it can't."""
    copies = max(1, min(int(copies or 1), 99))
    if sys.platform == "win32":
        _print_windows(printer, path, title, copies)
        return
    lp = shutil.which("lp")
    if not lp:
        raise OSError("this computer has no printing system (CUPS)")
    done = subprocess.run([lp, "-d", printer, "-n", str(copies), "-t", title[:120], "--", path],
                          capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        why = (done.stderr or done.stdout).strip().splitlines()
        raise OSError(why[-1] if why else f"lp failed ({done.returncode})")


def _pages(path):
    """The document's pages as PIL images, one at a time."""
    from PIL import Image
    if kind_of_file(path) == "pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(path)
        try:
            for page in pdf:
                yield page.render(scale=DPI / 72).to_pil()
        finally:
            pdf.close()
    else:
        with Image.open(path) as im:
            yield im.convert("RGB")


def _print_windows(printer, path, title, copies):
    import ctypes
    from ctypes import wintypes
    import numpy as np
    gdi = ctypes.WinDLL("gdi32")
    gdi.CreateDCW.restype = wintypes.HDC

    class DOCINFOW(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_int), ("lpszDocName", wintypes.LPCWSTR), ("lpszOutput", wintypes.LPCWSTR),
                    ("lpszDatatype", wintypes.LPCWSTR), ("fwType", wintypes.DWORD)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    hdc = gdi.CreateDCW("WINSPOOL", printer, None, None)
    if not hdc:
        raise OSError(f"couldn't open the printer {printer}")
    try:
        doc = DOCINFOW(ctypes.sizeof(DOCINFOW), title[:120], None, None, 0)
        if gdi.StartDocW(hdc, ctypes.byref(doc)) <= 0:
            raise OSError("the printer refused the document")
        width, height = gdi.GetDeviceCaps(hdc, 8), gdi.GetDeviceCaps(hdc, 10)    # HORZRES, VERTRES
        try:
            for _ in range(copies):
                for im in _pages(path):
                    if (im.width > im.height) != (width > height):          # turn it to fit the paper
                        im = im.rotate(90, expand=True)
                    scale = min(width / im.width, height / im.height)
                    w, h = int(im.width * scale), int(im.height * scale)
                    rgb = np.asarray(im.convert("RGB"))[:, :, ::-1]         # GDI wants BGR rows...
                    pad = (-rgb.shape[1] * 3) % 4                           # ...each a multiple of 4 bytes
                    rows = np.ascontiguousarray(rgb).reshape(rgb.shape[0], -1)
                    if pad:
                        rows = np.pad(rows, ((0, 0), (0, pad)))
                    bits = np.ascontiguousarray(rows).tobytes()
                    bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), im.width, -im.height, 1, 24, 0,
                                           0, 0, 0, 0, 0)
                    gdi.StartPage(hdc)
                    gdi.SetStretchBltMode(hdc, 4)                           # HALFTONE: smooth scaling
                    gdi.StretchDIBits(hdc, (width - w) // 2, (height - h) // 2, w, h, 0, 0, im.width, im.height,
                                      bits, ctypes.byref(bmi), 0, 0x00CC0020)  # DIB_RGB_COLORS, SRCCOPY
                    gdi.EndPage(hdc)
            gdi.EndDoc(hdc)
        except Exception:
            gdi.AbortDoc(hdc)
            raise
    finally:
        gdi.DeleteDC(hdc)


# ---------------------------------------------------------------- receiving a job (this computer prints)
def serve(peer, hdr, chan, printers, enabled, on_done):
    """One "print" connection. printers: this computer's printer names; on_done(text) tells the person."""
    printer = str(hdr.get("printer") or "")
    name = os.path.basename(str(hdr.get("name") or "document"))[:120] or "document"
    try:
        size = int(hdr.get("size") or 0)
        copies = int(hdr.get("copies") or 1)
    except (TypeError, ValueError):
        size, copies = 0, 1
    error = ("this computer doesn't share its printers" if not enabled else
             f"there's no printer called {printer} here" if printer not in printers else
             "the document is empty or too big" if not 0 < size <= MAX_JOB else "")
    if error:
        chan.send_json({"ok": False, "error": error})
        return
    chan.send_json({"ok": True})
    chan.settimeout(60)
    fd, path = tempfile.mkstemp(prefix="winlink-print-")
    try:
        got = 0
        with os.fdopen(fd, "wb") as f:
            while got < size:
                chunk = chan.read1(min(1 << 20, size - got))
                if not chunk:
                    raise ConnectionError("the document didn't all arrive")
                f.write(chunk)
                got += len(chunk)
        kind = kind_of_file(path)
        if kind is None:
            chan.send_json({"ok": False, "error": "only PDFs and pictures (JPEG, PNG) can be printed"})
            return
        try:
            print_file(printer, path, name, copies)
        except Exception as e:  # noqa: BLE001
            log.warning("printing %s from %s on %s failed: %s", name, peer.name, printer, e)
            chan.send_json({"ok": False, "error": f"{printer}: {e}"})
            return
        log.info("printing %s from %s on %s", name, peer.name, printer)
        chan.send_json({"ok": True, "msg": f"Printing on {printer}"})
        on_done(f"Printing {name} from {peer.name} on {printer}.")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# ---------------------------------------------------------------- sending a job (another computer prints)
def send(node, peer, printer, path, copies=1):
    """Print a file on another computer's printer. Returns the message to show; raises OSError."""
    kind = kind_of_file(path)
    if kind is None:
        raise OSError("only PDFs and pictures (JPEG, PNG) can be printed; save the document as a PDF first")
    size = os.path.getsize(path)
    if size > MAX_JOB:
        raise OSError("the document is too big")
    chan = node.dial(peer, "print")
    try:
        chan.settimeout(15)
        chan.send_json({"printer": printer, "name": os.path.basename(path), "size": size, "copies": copies})
        reply = chan.recv_json()
        if not reply.get("ok"):
            raise OSError(str(reply.get("error") or "it said no")[:200])
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                chan.sendall(chunk)
        chan.settimeout(180)                  # drawing pages on Windows can take a while
        reply = chan.recv_json()
        if not reply.get("ok"):
            raise OSError(str(reply.get("error") or "it couldn't print it")[:200])
        return str(reply.get("msg") or f"Printing on {printer}")
    finally:
        chan.close()


# ---------------------------------------------------------------- Mac: "Print with WinLink" in print dialogs
PDF_SERVICE = os.path.expanduser("~/Library/PDF Services/Print with WinLink")


def install_pdf_service(executable):
    """Mac: an entry under PDF in every app's print dialog. macOS runs it with the document saved as a
    PDF ($3); it hands that to WinLink, which asks which printer. Kept in step with where WinLink is."""
    script = ("#!/bin/sh\n# Print with WinLink: macOS calls this with (title, options, PDF file).\n"
              f'exec "{executable}" --print "$3"\n')
    try:
        if os.path.exists(PDF_SERVICE):
            with open(PDF_SERVICE, encoding="utf-8") as f:
                if f.read() == script:
                    return
        os.makedirs(os.path.dirname(PDF_SERVICE), exist_ok=True)
        with open(PDF_SERVICE, "w", encoding="utf-8") as f:
            f.write(script)
        os.chmod(PDF_SERVICE, 0o755)
    except OSError as e:
        log.debug("printers: couldn't add Print with WinLink to print dialogs: %s", e)


def remove_pdf_service():
    try:
        os.remove(PDF_SERVICE)
    except OSError:
        pass


def keep_copy(path):
    """macOS deletes the PDF as soon as the PDF service returns: keep our own copy to print from."""
    folder = os.path.join(tempfile.gettempdir(), "winlink-print")
    os.makedirs(folder, exist_ok=True)
    for old in os.listdir(folder):                 # copies from earlier days
        try:
            if time.time() - os.path.getmtime(os.path.join(folder, old)) > 86400:
                os.remove(os.path.join(folder, old))
        except OSError:
            pass
    dest = os.path.join(folder, os.path.basename(path) or "document.pdf")
    shutil.copyfile(path, dest)
    return dest

"""Salida de PCM s32le estéreo con poco colchón, para que el volumen se note al instante.
Linux: PulseAudio/PipeWire. Windows: waveOut. Si no abre, ffplay (con más retraso).
Cada salida tiene: write(bytes), flush() (callar ya), drain(), close(), lead y ok()."""
import ctypes as C
import os
import subprocess
import time

BUF = 0.08      # segundos en la placa: es lo que tarda en oírse un cambio de volumen
U32 = 0xFFFFFFFF


class _Pulse:
    lead = None     # write() frena solo: marca el ritmo la placa

    def __init__(self, rate):
        class Spec(C.Structure):
            _fields_ = [("format", C.c_int), ("rate", C.c_uint32), ("channels", C.c_uint8)]

        class Attr(C.Structure):
            _fields_ = [(n, C.c_uint32) for n in ("maxlength", "tlength", "prebuf", "minreq", "fragsize")]
        self.p = p = C.CDLL("libpulse-simple.so.0")
        p.pa_simple_new.restype = C.c_void_p
        p.pa_simple_write.argtypes = [C.c_void_p, C.c_char_p, C.c_size_t, C.c_void_p]
        for f in (p.pa_simple_flush, p.pa_simple_drain):
            f.argtypes = [C.c_void_p, C.c_void_p]
        p.pa_simple_free.argtypes = [C.c_void_p]
        size = int(rate * BUF) * 8
        self.h = p.pa_simple_new(None, b"FLACo!", 1, None, b"Musica", C.byref(Spec(7, rate, 2)), None,
                                 C.byref(Attr(U32, size, size // 2, U32, U32)), None)
        if not self.h:
            raise OSError("PulseAudio no abrió")

    def write(self, data):
        if self.p.pa_simple_write(self.h, data, len(data), None) < 0:
            self.h, h = None, self.h
            self.p.pa_simple_free(h)
            raise OSError("se cortó la salida de audio")

    def flush(self):
        if self.h:
            self.p.pa_simple_flush(self.h, None)

    def drain(self):
        if self.h:
            self.p.pa_simple_drain(self.h, None)

    def close(self):
        if self.h:
            self.p.pa_simple_free(self.h)
            self.h = None

    def ok(self):
        return bool(self.h)


class _WaveOut:
    lead = None

    def __init__(self, rate):
        from ctypes import wintypes as W

        class Fmt(C.Structure):
            _pack_ = 1
            _fields_ = [("tag", W.WORD), ("ch", W.WORD), ("rate", W.DWORD), ("bps", W.DWORD),
                        ("align", W.WORD), ("bits", W.WORD), ("extra", W.WORD)]

        class Hdr(C.Structure):
            _fields_ = [("data", C.c_void_p), ("len", W.DWORD), ("rec", W.DWORD), ("user", C.c_size_t),
                        ("flags", W.DWORD), ("loops", W.DWORD), ("next", C.c_void_p), ("res", C.c_size_t)]
        self.w, self.k = C.WinDLL("winmm"), C.WinDLL("kernel32")
        self.k.CreateEventW.restype = W.HANDLE
        self.k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
        self.k.CloseHandle.argtypes = [W.HANDLE]
        h = W.HANDLE
        self.w.waveOutOpen.argtypes = [C.POINTER(h), W.UINT, C.c_void_p, h, C.c_size_t, W.DWORD]
        for n in ("waveOutPrepareHeader", "waveOutWrite", "waveOutUnprepareHeader"):
            getattr(self.w, n).argtypes = [h, C.c_void_p, W.UINT]
        for n in ("waveOutReset", "waveOutClose"):
            getattr(self.w, n).argtypes = [h]
        self.ev = self.k.CreateEventW(None, False, False, None)
        self.h = h()
        fmt = Fmt(1, 2, rate, rate * 8, 8, 32, 0)
        if self.w.waveOutOpen(C.byref(self.h), U32, C.byref(fmt), self.ev, 0, 0x50000):
            self.k.CloseHandle(self.ev)
            raise OSError("waveOut no abrió")
        self.size = rate // 50 * 8          # 20 ms por bloque
        self.n = C.sizeof(Hdr)
        self.blocks = []
        for _ in range(int(BUF / 0.02)):
            buf = C.create_string_buffer(self.size)
            hdr = Hdr(C.addressof(buf), self.size)
            self.w.waveOutPrepareHeader(self.h, C.byref(hdr), self.n)
            hdr.flags |= 1                  # libre (WHDR_DONE)
            self.blocks.append((buf, hdr))

    def write(self, data):
        for i in range(0, len(data), self.size):
            part, limit = data[i:i + self.size], time.monotonic() + 2
            while not (free := next((b for b in self.blocks if b[1].flags & 1), None)):
                if time.monotonic() > limit:
                    raise OSError("la salida de audio no responde")
                self.k.WaitForSingleObject(self.ev, 20)
            buf, hdr = free
            C.memmove(buf, part, len(part))
            hdr.len, hdr.flags = len(part), hdr.flags & ~1
            if self.w.waveOutWrite(self.h, C.byref(hdr), self.n):
                hdr.flags |= 1
                raise OSError("se cortó la salida de audio")

    def flush(self):
        if self.h:
            self.w.waveOutReset(self.h)

    def drain(self):
        limit = time.monotonic() + 2
        while self.h and time.monotonic() < limit and not all(h.flags & 1 for _, h in self.blocks):
            time.sleep(0.005)

    def close(self):
        if self.h:
            self.flush()
            for _, hdr in self.blocks:
                self.w.waveOutUnprepareHeader(self.h, C.byref(hdr), self.n)
            self.w.waveOutClose(self.h)
            self.k.CloseHandle(self.ev)
            self.h = None

    def ok(self):
        return bool(self.h)


class _Ffplay:
    lead = 0.15

    def __init__(self, rate, exe):
        self.args = [exe, "-nodisp", "-autoexit", "-nostats", "-loglevel", "error", "-fflags", "nobuffer",
                     "-probesize", "32", "-analyzeduration", "0",
                     "-f", "s32le", "-ar", str(rate), "-ch_layout", "stereo", "-i", "pipe:0"]
        self.proc = None
        self._open()

    def _open(self):
        self.proc = subprocess.Popen(self.args, stdin=subprocess.PIPE,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        time.sleep(0.3)

    def write(self, data):
        if not self.proc:
            self._open()
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def flush(self):
        self.close()

    def drain(self):
        pass

    def close(self):
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def ok(self):
        return not self.proc or self.proc.poll() is None


def abrir(rate, ffplay=None):
    try:
        return (_WaveOut if os.name == "nt" else _Pulse)(rate)
    except (OSError, AttributeError) as e:
        if not ffplay:
            raise OSError(str(e))
        print(f"audio: {e}; uso ffplay", flush=True)
        return _Ffplay(rate, ffplay)

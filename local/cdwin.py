"""Lectora de CD en Windows: lo mismo que cd.py hace con ioctl en Linux, con DeviceIoControl."""
import ctypes
import struct
import threading
import time

SECTOR = 2352
READ_TOC, RAW_READ = 0x24000, 0x2403E
CHECK_MEDIA, EJECT_MEDIA, LOAD_MEDIA, MEDIA_REMOVAL = 0x2D0800, 0x2D4808, 0x2D480C, 0x2D4804
GENERIC_READ, SHARE_RW, OPEN_EXISTING, DRIVE_CDROM = 0x80000000, 3, 3, 5

def _kernel():
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = w.HANDLE
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    k.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD,
                                  ctypes.POINTER(w.DWORD), ctypes.c_void_p]
    k.CloseHandle.argtypes = [w.HANDLE]
    k.GetDriveTypeW.argtypes = [w.LPCWSTR]
    return k

def _error():
    code = ctypes.get_last_error()
    return OSError(code, ctypes.FormatError(code).strip())

def devices():
    k = _kernel()
    return [f"\\\\.\\{c}:" for c in "DEFGHIJKLMNOPQRSTUVWXYZ" if k.GetDriveTypeW(f"{c}:\\") == DRIVE_CDROM]

def root(dev):
    """La carpeta del disco: \\\\.\\D: -> D:\\"""
    return dev[-2:] + "\\"

def open_drive(dev):
    handle = _kernel().CreateFileW(dev, GENERIC_READ, SHARE_RW, None, OPEN_EXISTING, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise _error()
    return handle

def close_drive(handle):
    _kernel().CloseHandle(handle)

def ioctl(handle, code, data=b"", size=0):
    from ctypes import wintypes as w
    inp = ctypes.create_string_buffer(data, len(data)) if data else None
    out = ctypes.create_string_buffer(size) if size else None
    got = w.DWORD()
    if not _kernel().DeviceIoControl(handle, code, inp, len(data), out, size, ctypes.byref(got), None):
        raise _error()
    return out.raw[:got.value] if out else b""

def _once(dev, code, data=b"", size=0):
    handle = open_drive(dev)
    try:
        return ioctl(handle, code, data, size)
    finally:
        close_drive(handle)

def has_disc(dev):
    try:
        _once(dev, CHECK_MEDIA)
        return True
    except OSError:
        return False

_avisado = set()

def _sin_bandeja(motivo):
    """Anota una sola vez en flaco.log por qué no se puede saber cómo está la bandeja."""
    if motivo not in _avisado:
        _avisado.add(motivo)
        print(f"bandeja: no puedo leer el estado ({motivo})")

def _scsi(dev, cdb, size=0):
    """Manda un comando SCSI sin permisos de administrador (como ImgBurn).
    Devuelve (estado, sense, datos), o None si Windows no deja."""
    from ctypes import wintypes as w

    class Pass(ctypes.Structure):
        _fields_ = [("Length", w.USHORT), ("ScsiStatus", ctypes.c_ubyte), ("PathId", ctypes.c_ubyte),
                    ("TargetId", ctypes.c_ubyte), ("Lun", ctypes.c_ubyte), ("CdbLength", ctypes.c_ubyte),
                    ("SenseInfoLength", ctypes.c_ubyte), ("DataIn", ctypes.c_ubyte), ("DataTransferLength", w.ULONG),
                    ("TimeOutValue", w.ULONG), ("DataBufferOffset", ctypes.c_size_t), ("SenseInfoOffset", w.ULONG),
                    ("Cdb", ctypes.c_ubyte * 16), ("Relleno", w.ULONG), ("Sense", ctypes.c_ubyte * 32), ("Data", ctypes.c_ubyte * 8)]
    req = Pass(CdbLength=len(cdb), DataIn=1 if size else 2, DataTransferLength=size, TimeOutValue=3,
               SenseInfoLength=32, SenseInfoOffset=Pass.Sense.offset, DataBufferOffset=Pass.Data.offset if size else 0)
    paso = ctypes.alignment(ctypes.c_size_t)
    req.Length = (Pass.Cdb.offset + 16 + paso - 1) // paso * paso      # tamaño de SCSI_PASS_THROUGH: 56 (44 en 32 bits)
    req.Cdb[:len(cdb)] = cdb
    k = _kernel()
    handle = k.CreateFileW(dev, 0xC0000000, SHARE_RW, None, OPEN_EXISTING, 0, None)    # pide lectura y escritura
    if handle in (None, ctypes.c_void_p(-1).value):
        _sin_bandeja(f"no se pudo abrir la lectora: {_error()}")
        return None
    try:
        got = w.DWORD()
        total = ctypes.sizeof(req)
        if not k.DeviceIoControl(handle, 0x4D004, ctypes.byref(req), total, ctypes.byref(req), total, ctypes.byref(got), None):
            _sin_bandeja(f"Windows rechazó la consulta: {_error()}")
            return None
    finally:
        k.CloseHandle(handle)
    return req.ScsiStatus, bytes(req.Sense), bytes(req.Data[:size])

def _evento(dev):
    """El byte de estado del medio (bit 0: bandeja abierta, bit 1: hay disco), o None."""
    r = _scsi(dev, [0x4A, 1, 0, 0, 0x10, 0, 0, 0, 8, 0], 8)      # GET EVENT STATUS NOTIFICATION
    if not r or r[0] or r[2][2] & 0x87 != 4:
        return None
    return r[2][5]

_consultas, _ultimo, _cerrando = {}, {}, set()

def tray_open(dev, espera=1.0):
    """Como _bandeja, sin quedarse colgado: una lectora que estaba abierta y deja de contestar
    se está cerrando."""
    consulta = _consultas.get(dev)
    if not consulta:
        res = []
        hilo = threading.Thread(target=lambda: res.append(_bandeja(dev)), daemon=True)
        consulta = _consultas[dev] = (hilo, res)
        hilo.start()
    hilo, res = consulta
    hilo.join(espera)
    if hilo.is_alive():
        if _ultimo.get(dev):
            _cerrando.add(dev)
            _ultimo[dev] = False
    else:
        _consultas.pop(dev, None)
        _cerrando.discard(dev)
        _ultimo[dev] = res[0] if res else None
    return _ultimo.get(dev)

def tray_busy(dev):
    return dev in _cerrando

def _bandeja(dev):
    """True/False si se sabe cómo está la bandeja; None si la lectora no lo dice."""
    estado = _evento(dev)
    if estado is not None:
        return bool(estado & 1)
    if has_disc(dev):
        return False
    r = _scsi(dev, [0] * 6)                 # segundo intento: TEST UNIT READY
    if r is None:
        return None
    status, sense, _ = r
    if not status:
        return False
    if sense[12] == 0x3A and sense[13] in (1, 2):
        return sense[13] == 2               # 3A/01: vacía y cerrada; 3A/02: abierta
    return None

def drive_state(dev):
    """'listo', 'leyendo' o 'vacia'."""
    if has_disc(dev):
        return "listo"
    error = ctypes.get_last_error()
    medio = _evento(dev)
    if medio is not None and medio & 1:
        return "vacia"                      # bandeja abierta
    r = _scsi(dev, [0] * 6)                 # TEST UNIT READY
    if r is None:
        _sin_bandeja(f"sin SCSI, error {error}")
        return "vacia"                      # sin respuesta de la lectora no se adivina
    status, sense, _ = r
    key, asc = sense[2] & 0x0F, sense[12]
    if status and asc == 0x3A:
        return "vacia"                      # "no hay medio": manda sobre lo demás
    if (medio is not None and medio & 2) or not status or (key == 2 and asc == 4) or (key == 6 and asc == 0x28):
        return "leyendo"
    return "vacia"

_desde = {}                  # lectora -> cuándo empezó a leer
MAX_LECTURA = 90             # un disco rayado no puede dejar la pantalla girando para siempre

def loading():
    """True mientras una lectora está arrancando un disco."""
    cargando = False
    for dev in devices():
        if drive_state(dev) != "leyendo":
            _desde.pop(dev, None)
        elif time.monotonic() - _desde.setdefault(dev, time.monotonic()) < MAX_LECTURA:
            cargando = True
    return cargando

def parse_toc(raw):
    """CDROM_TOC -> ([(número, inicio, es_datos)], fin)."""
    entries, leadout = [], 0
    for i in range(4, min(len(raw), struct.unpack(">H", raw[:2])[0] + 2) - 7, 8):
        _, flags, number, _, _, m, s, f = raw[i:i + 8]
        lba = (m * 60 + s) * 75 + f - 150
        if number == 0xAA:
            leadout = lba
        else:
            entries.append((number, lba, bool(flags & 4)))
    return entries, leadout

def read_toc(layout):
    for dev in devices():
        try:
            entries, leadout = parse_toc(_once(dev, READ_TOC, size=804))
        except (OSError, struct.error, ValueError):
            continue
        tracks = layout(entries, leadout) if leadout else []
        if tracks:
            return dev, tracks
    return None, []

def read_sectors(handle, lba, count):
    # RAW_READ_INFO: el desplazamiento se cuenta en sectores de 2048; modo 2 = audio de CD
    data = ioctl(handle, RAW_READ, struct.pack("<qII", lba * 2048, count, 2), SECTOR * count)
    if len(data) != SECTOR * count:
        raise OSError("lectura incompleta")
    return data

def eject(tries=12):
    dev = next((d for d in devices() if has_disc(d)), None) or next(iter(devices()), None)
    if not dev:
        return "No hay lectora"
    error = ""
    for _ in range(tries):
        try:
            _once(dev, MEDIA_REMOVAL, b"\0")
            _once(dev, EJECT_MEDIA)
            return ""
        except OSError as e:
            error = e.strerror or str(e)
            time.sleep(0.25)
    return f"No se pudo expulsar ({error})"

def close_tray():
    target = next((d for d in devices() if not has_disc(d)), None)
    if not target:
        return "No hay lectora"
    try:
        _once(target, LOAD_MEDIA)
    except OSError as e:
        return f"Esta lectora no se pudo cerrar sola ({e.strerror or e}): empujá la bandeja"
    return ""

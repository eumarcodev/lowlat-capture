"""Read-only probe of the MS2131 vendor HID interface (MI_04).

Only sends command 0xB5 (read one XDATA byte). Never sends B6/C6/F7/F8/FE.
Stdlib + ctypes only (Windows hid.dll / setupapi.dll).
"""
import ctypes
import ctypes.wintypes as wt
import sys

setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
hid = ctypes.WinDLL("hid", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("d1", wt.DWORD), ("d2", wt.WORD), ("d3", wt.WORD), ("d4", ctypes.c_ubyte * 8)]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("guid", GUID), ("flags", wt.DWORD), ("reserved", ctypes.c_void_p)]


DIGCF_PRESENT, DIGCF_DEVICEINTERFACE = 0x2, 0x10
GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
FILE_SHARE_RW = 0x3
OPEN_EXISTING = 3
INVALID_HANDLE = ctypes.c_void_p(-1).value

setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), wt.DWORD,
                                                 ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
                                                      ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
k32.CreateFileW.restype = ctypes.c_void_p
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
k32.CloseHandle.argtypes = [ctypes.c_void_p]
hid.HidD_SetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.ULONG]
hid.HidD_GetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.ULONG]


def find_path(matches=("vid_345f&pid_2131&mi_04",)):
    """First HID interface path that contains one of the (lower-case) match strings."""
    g = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(g))
    hset = setupapi.SetupDiGetClassDevsW(ctypes.byref(g), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    try:
        i = 0
        while True:
            d = SP_DEVICE_INTERFACE_DATA()
            d.cbSize = ctypes.sizeof(d)
            if not setupapi.SetupDiEnumDeviceInterfaces(hset, None, ctypes.byref(g), i, ctypes.byref(d)):
                return None
            i += 1
            need = wt.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailW(hset, ctypes.byref(d), None, 0, ctypes.byref(need), None)
            buf = ctypes.create_string_buffer(need.value)
            ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if not setupapi.SetupDiGetDeviceInterfaceDetailW(hset, ctypes.byref(d), buf, need, None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            if any(m in path.lower() for m in matches):
                return path
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hset)


class Card:
    def __init__(self):
        path = find_path()
        if not path:
            raise SystemExit("MI_04 HID interface not found")
        print("HID path:", path)
        self.h = k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_RW, None, OPEN_EXISTING, 0, None)
        if self.h in (None, INVALID_HANDLE):
            raise SystemExit(f"CreateFile failed: {ctypes.get_last_error()}")

    def read_x(self, addr):
        out = (ctypes.c_ubyte * 9)(0x01, 0xB5, addr >> 8, addr & 0xFF)  # READ only
        if not hid.HidD_SetFeature(self.h, out, 9):
            raise OSError(f"SetFeature failed: {ctypes.get_last_error()}")
        inp = (ctypes.c_ubyte * 9)(0x01)
        if not hid.HidD_GetFeature(self.h, inp, 9):
            raise OSError(f"GetFeature failed: {ctypes.get_last_error()}")
        r = bytes(inp)
        if r[1:4] != bytes(out[1:4]):
            raise OSError(f"unexpected reply {r.hex()}")
        return r[4]

    def read_block(self, addr, n):
        return bytes(self.read_x(a) for a in range(addr, addr + n))

    def close(self):
        k32.CloseHandle(self.h)


def be16(b, o):
    return (b[o] << 8) | b[o + 1]


def main():
    c = Card()
    try:
        print(f"XDATA 0xF800 (ROM chip id, 0x00 on MS2130): {c.read_x(0xF800):#04x}")
        print(f"IRAM 0x30 (UVC format: 1=MJPEG 2=YUY2):     {c.read_x(0x0030):#04x}")
        print(f"0xF007 (stream state, &3==3 running):       {c.read_x(0xF007):#04x}")
        tin = c.read_block(0x22B3, 0x10)
        print("0x22B3 input timing:", tin.hex(" "), f"pclk(10kHz)={be16(c.read_block(0x22BC, 2), 0)}")
        print("0x22D9 output record:", c.read_block(0x22D9, 21).hex(" "))
        print("0x268C stored size limit:", c.read_block(0x268C, 4).hex(" "))
        print("0xF622 output timing regs:", c.read_block(0xF622, 16).hex(" "))
        print("0xF006 out pclk div:", hex(c.read_x(0xF006)))
        print("0xF591..96 / F584..89 buffer windows:", c.read_block(0xF591, 6).hex(" "), "/",
              c.read_block(0xF584, 6).hex(" "))
        print("0x7B00 (BVDB marker?):", c.read_block(0x7B00, 4))
        a = [c.read_x(0xF1AC) for _ in range(5)]
        e = [c.read_x(0xE160) & 1 for _ in range(20)]
        print("0xF1AC samples:", [hex(x) for x in a], " 0xE160 bit0 samples:", e)
    finally:
        c.close()


if __name__ == "__main__":
    sys.exit(main())

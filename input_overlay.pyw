"""Оверлей клавиатуры и мыши для Windows. Только показывает нажатия:
ничего не записывает на диск и никуда не отправляет.

Ctrl+Alt+F8  закрепить (клики проходят насквозь) / открепить
Ctrl+Alt+F9  выход
Пока не закреплено: тащить левой кнопкой, правый клик закрывает.
"""
import ctypes
import math
import queue
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes as W
from tkinter import messagebox

if sys.platform != "win32":
    messagebox.showerror("Оверлей", "Программа работает только в Windows.")
    sys.exit(1)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", W.USHORT), ("usUsage", W.USHORT),
                ("dwFlags", W.DWORD), ("hwndTarget", W.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", W.DWORD), ("dwSize", W.DWORD),
                ("hDevice", W.HANDLE), ("wParam", W.WPARAM)]


class _BTN(ctypes.Structure):
    _fields_ = [("flags", W.USHORT), ("data", W.USHORT)]


class _BTNU(ctypes.Union):
    _fields_ = [("all", W.ULONG), ("b", _BTN)]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [("usFlags", W.USHORT), ("u", _BTNU), ("raw", W.ULONG),
                ("x", W.LONG), ("y", W.LONG), ("extra", W.ULONG)]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [("MakeCode", W.USHORT), ("Flags", W.USHORT), ("Reserved", W.USHORT),
                ("VKey", W.USHORT), ("Message", W.UINT), ("extra", W.ULONG)]


class _DATA(ctypes.Union):
    _fields_ = [("mouse", RAWMOUSE), ("kb", RAWKEYBOARD)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("data", _DATA)]


class DEVLIST(ctypes.Structure):
    _fields_ = [("hDevice", W.HANDLE), ("dwType", W.DWORD)]


class DEVINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("dwType", W.DWORD), ("v", W.DWORD * 6)]


user32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [ctypes.c_int] * 4 + [
    W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
user32.CreateWindowExW.restype = W.HWND
user32.GetRawInputData.argtypes = [W.HANDLE, W.UINT, ctypes.c_void_p,
                                   ctypes.POINTER(W.UINT), W.UINT]
user32.GetRawInputDeviceInfoW.argtypes = [W.HANDLE, W.UINT, ctypes.c_void_p,
                                          ctypes.POINTER(W.UINT)]
user32.GetRawInputDeviceList.argtypes = [ctypes.c_void_p, ctypes.POINTER(W.UINT), W.UINT]
user32.GetParent.argtypes = [W.HWND]
user32.GetParent.restype = W.HWND
user32.GetWindowLongW.argtypes = [W.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [W.HWND, ctypes.c_int, W.LONG]
user32.SetWindowPos.argtypes = [W.HWND, W.HWND] + [ctypes.c_int] * 4 + [W.UINT]
kernel32.GetModuleHandleW.restype = W.HMODULE

events = queue.Queue()


def wndproc(hwnd, msg, wparam, lparam):
    if msg == 0x00FF:  # WM_INPUT
        ri = RAWINPUT()
        size = W.UINT(ctypes.sizeof(ri))
        got = user32.GetRawInputData(lparam, 0x10000003, ctypes.byref(ri),
                                     ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER))
        if got != 0xFFFFFFFF:
            if ri.header.dwType == 1:
                k = ri.data.kb
                if k.VKey != 0xFF:
                    events.put(("key", k.MakeCode, k.Flags, k.VKey))
            elif ri.header.dwType == 0:
                m = ri.data.mouse
                events.put(("mouse", m.usFlags, m.u.b.flags, m.u.b.data, m.x, m.y))
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


proc = WNDPROC(wndproc)


def input_thread():
    """Raw Input видит ввод даже в играх, где курсор заблокирован."""
    inst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASS(lpfnWndProc=proc, hInstance=inst, lpszClassName="InputOverlayRaw")
    user32.RegisterClassW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(0, wc.lpszClassName, None, 0, 0, 0, 0, 0,
                                  W.HWND(-3), None, inst, None)
    devs = (RAWINPUTDEVICE * 2)(RAWINPUTDEVICE(1, 2, 0x100, hwnd),
                                RAWINPUTDEVICE(1, 6, 0x100, hwnd))
    if not user32.RegisterRawInputDevices(devs, 2, ctypes.sizeof(RAWINPUTDEVICE)):
        events.put(("error",))
        return
    msg = W.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.DispatchMessageW(ctypes.byref(msg))


def detect():
    """Что Windows знает о подключённых клавиатурах и мышах."""
    n = W.UINT(0)
    size = ctypes.sizeof(DEVLIST)
    user32.GetRawInputDeviceList(None, ctypes.byref(n), size)
    arr = (DEVLIST * (n.value + 4))()
    n = W.UINT(len(arr))
    count = user32.GetRawInputDeviceList(arr, ctypes.byref(n), size)
    kb, mice, keys, buttons = 0, 0, 0, 0
    if count == 0xFFFFFFFF:
        return kb, mice, keys, buttons
    for d in arr[:count]:
        info = DEVINFO(cbSize=ctypes.sizeof(DEVINFO))
        cb = W.UINT(info.cbSize)
        res = user32.GetRawInputDeviceInfoW(d.hDevice, 0x2000000B,
                                            ctypes.byref(info), ctypes.byref(cb))
        if res in (0, 0xFFFFFFFF):
            continue
        if d.dwType == 1:
            kb += 1
            keys = max(keys, info.v[5])
        elif d.dwType == 0:
            mice += 1
            buttons = max(buttons, info.v[1])
    return kb, mice, keys, buttons


# Раскладка: (подпись, скан-код, x, y, ширина, высота). 0xE0xx = расширенные.
def build_layout():
    keys = []

    def row(y, x, items):
        for item in items:
            if isinstance(item, (int, float)):
                x += item
                continue
            label, code = item[:2]
            w = item[2] if len(item) > 2 else 1
            h = item[3] if len(item) > 3 else 1
            keys.append((label, code, x, y, w, h))
            x += w

    row(0, 0, [("Esc", 1), 1, ("F1", 59), ("F2", 60), ("F3", 61), ("F4", 62), .5,
               ("F5", 63), ("F6", 64), ("F7", 65), ("F8", 66), .5,
               ("F9", 67), ("F10", 68), ("F11", 87), ("F12", 88)])
    row(1.5, 0, [("`", 41)] + [(c, 2 + i) for i, c in enumerate("1234567890-=")] + [("⌫", 14, 2)])
    row(2.5, 0, [("Tab", 15, 1.5)] + [(c, 16 + i) for i, c in enumerate("QWERTYUIOP[]")]
        + [("\\", 43, 1.5)])
    row(3.5, 0, [("Caps", 58, 1.75)] + [(c, 30 + i) for i, c in enumerate("ASDFGHJKL;'")]
        + [("Enter", 28, 2.25)])
    row(4.5, 0, [("Shift", 42, 2.25)] + [(c, 44 + i) for i, c in enumerate("ZXCVBNM,./")]
        + [("Shift", 54, 2.75)])
    row(5.5, 0, [("Ctrl", 29, 1.25), ("Win", 0xE05B, 1.25), ("Alt", 56, 1.25),
                 ("Space", 57, 6.25), ("Alt", 0xE038, 1.25), ("Win", 0xE05C, 1.25),
                 ("Menu", 0xE05D, 1.25), ("Ctrl", 0xE01D, 1.25)])
    row(0, 15.25, [("PrtS", 0xE037), ("ScrL", 70), ("Paus", "pause")])
    row(1.5, 15.25, [("Ins", 0xE052), ("Home", 0xE047), ("PgUp", 0xE049)])
    row(2.5, 15.25, [("Del", 0xE053), ("End", 0xE04F), ("PgDn", 0xE051)])
    row(4.5, 16.25, [("↑", 0xE048)])
    row(5.5, 15.25, [("←", 0xE04B), ("↓", 0xE050), ("→", 0xE04D)])
    row(1.5, 18.5, [("Num", 69), ("/", 0xE035), ("*", 55), ("-", 74)])
    row(2.5, 18.5, [("7", 71), ("8", 72), ("9", 73), ("+", 78, 1, 2)])
    row(3.5, 18.5, [("4", 75), ("5", 76), ("6", 77)])
    row(4.5, 18.5, [("1", 79), ("2", 80), ("3", 81), ("Ent", 0xE01C, 1, 2)])
    row(5.5, 18.5, [("0", 82, 2), (".", 83)])
    return keys


U = 34
BG, KEY, HOT, FG = "#15161a", "#2b2e36", "#ff9f1c", "#f2f2f2"
WIDTH, HEIGHT = int(28 * U), int(8.8 * U)


class Overlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.85)
        x = max(0, (self.root.winfo_screenwidth() - WIDTH) // 2)
        y = max(0, self.root.winfo_screenheight() - HEIGHT - 80)
        self.root.geometry(f"{WIDTH}x{HEIGHT}+{x}+{y}")
        self.c = tk.Canvas(self.root, width=WIDTH, height=HEIGHT, bg=BG, highlightthickness=0)
        self.c.pack()
        self.keys, self.down, self.extra = {}, {}, 0
        self.buttons, self.locked = {}, False
        self.lastabs = None
        self.vec, self.vec_time = (0, 0), 0

        for label, code, kx, ky, w, h in build_layout():
            self.add_key(code, label, kx, ky, w, h)
        self.draw_mouse()
        self.status = self.c.create_text(8, HEIGHT - 12, anchor="w", fill="#9aa0aa",
                                         font=("Segoe UI", 9))
        self.c.bind("<ButtonPress-1>", self.grab)
        self.c.bind("<B1-Motion>", self.drag)
        self.c.bind("<Button-3>", lambda e: self.root.destroy())

        self.root.update_idletasks()
        self.hwnd = user32.GetParent(self.root.winfo_id())
        self.set_style()
        threading.Thread(target=input_thread, daemon=True).start()
        self.tick()
        self.keep_on_top()
        self.refresh_devices()

    def add_key(self, code, label, x, y, w=1, h=1):
        x1, y1 = 8 + x * U, 8 + y * U
        rect = self.c.create_rectangle(x1, y1, x1 + w * U - 3, y1 + h * U - 3,
                                       fill=KEY, outline="")
        self.c.create_text(x1 + (w * U - 3) / 2, y1 + (h * U - 3) / 2, text=label,
                           fill=FG, font=("Segoe UI", 8))
        self.keys[code] = rect

    def draw_mouse(self):
        x = 8 + 23.3 * U
        def box(x1, y1, x2, y2, label):
            r = self.c.create_rectangle(x1, y1, x2, y2, fill=KEY, outline="")
            t = self.c.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=label,
                                   fill=FG, font=("Segoe UI", 8))
            return r, t
        self.buttons["L"] = box(x, 8, x + 1.7 * U, 8 + 2 * U, "ЛКМ")
        self.buttons["M"] = box(x + 1.8 * U, 8, x + 2.6 * U, 8 + 2 * U, "СКМ")
        self.buttons["R"] = box(x + 2.7 * U, 8, x + 4.4 * U, 8 + 2 * U, "ПКМ")
        self.buttons["X2"] = box(x, 8 + 2.2 * U, x + 1.1 * U, 8 + 3 * U, "M5")
        self.buttons["X1"] = box(x, 8 + 3.1 * U, x + 1.1 * U, 8 + 3.9 * U, "M4")
        self.cx, self.cy, self.r = x + 2.8 * U, 8 + 4.5 * U, 1.5 * U
        self.c.create_oval(self.cx - self.r, self.cy - self.r, self.cx + self.r,
                           self.cy + self.r, outline="#555a66", width=2)
        self.arrow = self.c.create_line(self.cx, self.cy, self.cx, self.cy, fill=HOT,
                                        width=5, arrow="last", state="hidden")

    def flash(self, name):
        rect = self.buttons[name][0]
        self.c.itemconfig(rect, fill=HOT)
        self.root.after(150, lambda: self.c.itemconfig(rect, fill=KEY))

    def on_key(self, make, flags, vk):
        up = bool(flags & 1)
        if flags & 4:
            code = "pause"
        elif make:
            code = make | (0xE000 if flags & 2 else 0)
        else:
            code = ("vk", vk)
        if code not in self.keys:  # клавиша не из стандартной раскладки
            if self.extra >= 20:
                return
            name = ctypes.create_unicode_buffer(32)
            user32.GetKeyNameTextW((make << 16) | (bool(flags & 2) << 24), name, 32)
            self.add_key(code, (name.value or f"VK{vk}")[:5], self.extra * 1.1, 6.6)
            self.extra += 1
        if up:
            self.down.pop(code, None)
            self.c.itemconfig(self.keys[code], fill=KEY)
            return
        first = code not in self.down
        self.down[code] = (vk, time.time())
        self.c.itemconfig(self.keys[code], fill=HOT)
        ctrl = 29 in self.down or 0xE01D in self.down
        alt = 56 in self.down or 0xE038 in self.down
        if first and ctrl and alt and vk == 0x77:  # F8
            self.locked = not self.locked
            self.set_style()
            self.refresh_status()
        if first and ctrl and alt and vk == 0x78:  # F9
            self.root.destroy()

    def on_mouse(self, mflags, bflags, data, dx, dy):
        for bit, name in enumerate(("L", "R", "M", "X1", "X2")):
            if bflags & (1 << (bit * 2)):
                self.c.itemconfig(self.buttons[name][0], fill=HOT)
            if bflags & (2 << (bit * 2)):
                self.c.itemconfig(self.buttons[name][0], fill=KEY)
        if bflags & 0xC00:  # колесо
            self.flash("M")
            positive = data < 0x8000
            if bflags & 0x400:
                text = "СКМ ▲" if positive else "СКМ ▼"
            else:
                text = "СКМ ▶" if positive else "СКМ ◀"
            self.c.itemconfig(self.buttons["M"][1], text=text)
        if mflags & 1:  # абсолютные координаты (планшет, удалённый доступ)
            old, self.lastabs = self.lastabs, (dx, dy)
            dx, dy = (dx - old[0], dy - old[1]) if old else (0, 0)
        if dx or dy:
            self.vec = (self.vec[0] * 0.5 + dx, self.vec[1] * 0.5 + dy)
            self.vec_time = time.time()

    def tick(self):
        try:
            while True:
                e = events.get_nowait()
                if e[0] == "key":
                    self.on_key(*e[1:])
                elif e[0] == "mouse":
                    self.on_mouse(*e[1:])
                else:
                    messagebox.showerror("Оверлей", "Не удалось подключиться к вводу.")
                    self.root.destroy()
        except queue.Empty:
            pass
        except tk.TclError:
            return
        now = time.time()
        for code, (vk, since) in list(self.down.items()):
            # если Windows не прислала отпускание, клавиша не должна залипнуть
            if now - since > 1 and not user32.GetAsyncKeyState(vk) & 0x8000:
                self.down.pop(code)
                self.c.itemconfig(self.keys[code], fill=KEY)
        dx, dy = self.vec
        length = math.hypot(dx, dy)
        if length and now - self.vec_time < 0.12:
            size = min(self.r, 12 + length * 2)
            self.c.coords(self.arrow, self.cx, self.cy,
                          self.cx + dx / length * size, self.cy + dy / length * size)
            self.c.itemconfig(self.arrow, state="normal")
        else:
            self.vec = (0, 0)
            self.c.itemconfig(self.arrow, state="hidden")
        self.root.after(15, self.tick)

    def set_style(self):
        style = user32.GetWindowLongW(self.hwnd, -20)
        style |= 0x80000 | 0x08000000 | 0x80  # layered, не забирает фокус, без панели задач
        style = style | 0x20 if self.locked else style & ~0x20
        user32.SetWindowLongW(self.hwnd, -20, style)

    def keep_on_top(self):
        user32.SetWindowPos(self.hwnd, W.HWND(-1), 0, 0, 0, 0, 0x13)
        self.root.after(500, self.keep_on_top)

    def refresh_status(self):
        kb, mice, keys, buttons = self.info
        mode = "закреплено" if self.locked else "можно двигать"
        self.c.itemconfig(self.status, text=(
            f"Клавиатур: {kb} (клавиш по данным драйвера: {keys})  |  "
            f"Мышей: {mice} (кнопок: {buttons})  |  {mode}  |  "
            "Ctrl+Alt+F8 закрепить, F9 выход"))

    def refresh_devices(self):
        self.info = detect()
        self.refresh_status()
        self.root.after(3000, self.refresh_devices)

    def grab(self, e):
        self.gx, self.gy = e.x, e.y

    def drag(self, e):
        self.root.geometry(f"+{e.x_root - self.gx}+{e.y_root - self.gy}")


if __name__ == "__main__":
    try:
        user32.SetProcessDPIAware()
        Overlay().root.mainloop()
    except Exception as error:
        messagebox.showerror("Оверлей", repr(error))

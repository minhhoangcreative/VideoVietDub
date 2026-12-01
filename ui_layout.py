from __future__ import annotations

from ctypes import POINTER, Structure, WinDLL, byref, sizeof
from ctypes.wintypes import BOOL, DWORD, HANDLE, HWND, RECT, UINT
import tkinter as tk
from tkinter import font, ttk


USER32 = WinDLL("user32", use_last_error=True)


class MonitorInfo(Structure):
    _fields_ = [("size", DWORD), ("monitor", RECT), ("work", RECT), ("flags", DWORD)]


def enable_high_dpi():
    if hasattr(USER32, "SetProcessDpiAwarenessContext"):
        USER32.SetProcessDpiAwarenessContext.argtypes = (HANDLE,)
        USER32.SetProcessDpiAwarenessContext.restype = BOOL
        if USER32.SetProcessDpiAwarenessContext(-4):  # Per-monitor v2
            return
    USER32.SetProcessDPIAware()


def window_dpi(window):
    if hasattr(USER32, "GetDpiForWindow"):
        USER32.GetDpiForWindow.argtypes = (HWND,)
        USER32.GetDpiForWindow.restype = UINT
        dpi = USER32.GetDpiForWindow(window.winfo_id())
        if dpi:
            return dpi
    return round(float(window.tk.call("tk", "scaling")) * 72)


def work_area(window):
    USER32.MonitorFromWindow.argtypes = (HWND, DWORD)
    USER32.MonitorFromWindow.restype = HANDLE
    USER32.GetMonitorInfoW.argtypes = (HANDLE, POINTER(MonitorInfo))
    USER32.GetMonitorInfoW.restype = BOOL
    monitor = USER32.MonitorFromWindow(window.winfo_id(), 2)
    info = MonitorInfo(size=sizeof(MonitorInfo))
    if monitor and USER32.GetMonitorInfoW(monitor, byref(info)):
        return info.work.left, info.work.top, info.work.right, info.work.bottom
    return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()


class Display:
    def __init__(self, root):
        self.root = root
        self.dpi = 0
        self.fonts = {}
        self.font_sizes = {
            "body": (10, "normal"), "title": (23, "bold"), "section": (13, "bold"),
            "activity": (11, "bold"), "step": (9, "bold"), "state": (9, "normal"),
            "editor": (11, "normal"),
        }
        self.refresh()

    def px(self, size):
        return round(size * self.dpi / 96)

    def spacing(self, *values):
        return tuple(self.px(value) for value in values)

    def refresh(self):
        dpi = window_dpi(self.root)
        if dpi == self.dpi:
            return False
        self.dpi = dpi
        self.root.tk.call("tk", "scaling", dpi / 72)
        # Named fonts can update existing widgets after a monitor change. Negative sizes
        # are device pixels, so Tk does not apply its point scaling a second time.
        for name, (points, weight) in self.font_sizes.items():
            size = -round(points * dpi / 72)
            if name in self.fonts:
                self.fonts[name].configure(size=size)
            else:
                self.fonts[name] = font.Font(root=self.root, family="Segoe UI", size=size, weight=weight)
        self.root.option_add("*TCombobox*Listbox.font", str(self.fonts["body"]))
        return True

    def size_window(self, window, preferred, minimum, *, parent=None, offset=0):
        left, top, right, bottom = work_area(parent or window)
        width = min(self.px(preferred[0]), right - left - self.px(22))
        height = min(self.px(preferred[1]), bottom - top - self.px(48))
        if parent:
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        else:
            shift = self.px(26) * (offset % 6)
            x = left + (right - left - width) // 2 + shift
            y = top + (bottom - top - height - self.px(30)) // 2 + shift
        x = max(left, min(x, right - width - self.px(12)))
        y = max(top, min(y, bottom - height - self.px(40)))
        window.geometry(f"{width}x{height}+{x}+{y}")
        self.set_minimum(window, minimum)

    def set_minimum(self, window, minimum):
        left, top, right, bottom = work_area(window)
        window.minsize(min(self.px(minimum[0]), right - left - self.px(22)),
                       min(self.px(minimum[1]), bottom - top - self.px(48)))


class Flow(ttk.Frame):
    """Lay out controls in order, wrapping at their requested widths."""

    def __init__(self, parent, display, *, style, gap=6, inset=0):
        super().__init__(parent, style=style)
        self.display = display
        self.gap = gap
        self.inset = inset
        self.row_style = style.removeprefix("Toolbar.")
        self.items = []
        self.rows = []
        self.layout = None
        self.columnconfigure(0, weight=1)
        self.bind("<Configure>", self.reflow)

    def add(self, widget, *, grow=0):
        self.items.append((widget, grow))

    def reflow(self, _event=None):
        gap = self.display.px(self.gap)
        widths = [widget.winfo_reqwidth() for widget, _ in self.items]
        groups = [[]]
        width_available = self.winfo_width() - self.display.px(self.inset)
        remaining = width_available
        if remaining <= 1:
            return
        for index, width in enumerate(widths):
            if groups[-1] and width + gap > remaining:
                groups.append([])
                remaining = width_available
            if groups[-1]:
                remaining -= gap
            groups[-1].append(index)
            remaining -= width
        layout = (groups, gap)
        if self.layout == layout:
            return
        self.layout = layout
        for widget, _ in self.items:
            widget.grid_forget()
        for row in self.rows:
            row.grid_remove()
        for row_index, group in enumerate(groups):
            if row_index == len(self.rows):
                self.rows.append(ttk.Frame(self, style=self.row_style))
            row = self.rows[row_index]
            row.grid(row=row_index, column=0, sticky="ew", pady=(gap if row_index else 0, 0))
            for column in range(row.grid_size()[0]):
                row.columnconfigure(column, weight=0)
            for column, index in enumerate(group):
                widget, grow = self.items[index]
                row.columnconfigure(column, weight=grow)
                widget.grid(in_=row, row=0, column=column, sticky="sew", padx=(gap if column else 0, 0))
                # The controls keep the same Tk parent as the row frames so they can reflow.
                widget.lift(row)
            row.columnconfigure(len(group), weight=1 if not any(self.items[i][1] for i in group) else 0)


def wrap_label(label, container, inset=0):
    def fit(_event=None):
        # Clam's label element adds a small border around the wrapped text.
        width = max(1, container.winfo_width() - (inset() if callable(inset) else inset) - 6)
        if width > 1 and int(label["wraplength"] or 0) != width:
            label.configure(wraplength=width)
    container.bind("<Configure>", fit, add="+")
    container.after_idle(fit)


def scrollbars(parent, widget, *, horizontal=False):
    y = ttk.Scrollbar(parent, orient="vertical", command=widget.yview, takefocus=False)
    y.grid(row=0, column=1, sticky="ns")
    widget.configure(yscrollcommand=y.set)
    if horizontal:
        x = ttk.Scrollbar(parent, orient="horizontal", command=widget.xview, takefocus=False)
        x.grid(row=1, column=0, sticky="ew")
        widget.configure(xscrollcommand=x.set)
        return x


class ScrollPage(ttk.Frame):
    def __init__(self, parent, background, **body_options):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=background, highlightthickness=0, borderwidth=0, takefocus=False)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scrollbars(self, self.canvas)
        self.body = ttk.Frame(self.canvas, **body_options)
        self.window = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.canvas.bind("<Configure>", self.update_view)
        self.body.bind("<Configure>", self.update_view)
        self.pending = None
        parent.bind("<Configure>", self.schedule_view, add="+")
        parent.bind("<MouseWheel>", self.mousewheel, add="+")
        parent.bind("<FocusIn>", self.focus_visible, add="+")
        self.bind("<Destroy>", self.stop)

    def stop(self, event):
        if event.widget is self and self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None

    def update_view(self, _event=None):
        width = self.canvas.winfo_width()
        height = max(self.canvas.winfo_height(), self.body.winfo_reqheight())
        if (width, height) != tuple(int(self.canvas.itemcget(self.window, k)) for k in ("width", "height")):
            self.canvas.itemconfigure(self.window, width=width, height=height)
            self.canvas.configure(scrollregion=(0, 0, width, height))

    def schedule_view(self, _event=None):
        if self.pending is None:
            self.pending = self.after_idle(self.flush_view)

    def flush_view(self):
        self.pending = None
        self.update_view()

    def mousewheel(self, event):
        if self.contains(event.widget) and not isinstance(event.widget, (tk.Text, ttk.Treeview, ttk.Scrollbar)):
            steps = int(event.delta / 120)
            if steps and self.canvas.yview() != (0.0, 1.0):
                self.canvas.yview_scroll(-steps, "units")
                return "break"

    def contains(self, widget):
        return str(widget).startswith(str(self.body) + ".") or widget in (self.body, self.canvas)

    def reveal(self, widget):
        if self.contains(widget):
            position = widget.winfo_rooty() - self.body.winfo_rooty()
            start = self.canvas.canvasy(0)
            height = self.canvas.winfo_height()
            end = position + widget.winfo_height()
            if position < start:
                self.canvas.yview_moveto(position / self.body.winfo_height())
            elif end > start + height:
                self.canvas.yview_moveto(min(position, end - height) / self.body.winfo_height())

    def focus_visible(self, event):
        if self.contains(event.widget):
            self.reveal(event.widget)

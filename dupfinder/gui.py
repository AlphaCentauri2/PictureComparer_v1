"""Grafische Oberflaeche (tkinter) fuer den Bild-Duplikat-Finder."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from .scanner import (
    MODE_FILE,
    MODE_LABELS,
    MODE_PHASH,
    MODE_PIXEL,
    DuplicateGroup,
    ImageInfo,
    find_duplicates,
    move_files,
)

CHECKED = "☑"
UNCHECKED = "☐"


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Bild-Duplikat-Finder")
        self.geometry("1150x720")
        self.minsize(900, 600)

        self.source_var = tk.StringVar()
        self.dest_var = tk.StringVar()
        self.recursive_var = tk.BooleanVar(value=True)
        self.structure_var = tk.BooleanVar(value=True)
        self.mode_var = tk.StringVar(value=MODE_PHASH)
        self.threshold_var = tk.IntVar(value=6)
        self.status_var = tk.StringVar(value="Bitte Quellordner wählen und auf 'Suchen' klicken.")

        self.groups: list[DuplicateGroup] = []
        self.errors: list[ImageInfo] = []
        self.row_map: dict[str, tuple[int, int]] = {}
        self.checked: set[str] = set()
        self.cancel_event = threading.Event()
        self.events: queue.Queue = queue.Queue()
        self.scan_thread: threading.Thread | None = None
        self.preview_image: ImageTk.PhotoImage | None = None

        self._build_widgets()
        self.after(100, self._poll_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------ Oberfläche
    def _build_widgets(self) -> None:
        top = ttk.Frame(self, padding=8)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Bildordner:").grid(row=0, column=0, sticky=tk.W)
        ttk.Entry(top, textvariable=self.source_var, width=70).grid(
            row=0, column=1, sticky=tk.EW, padx=4)
        ttk.Button(top, text="Ordner wählen …",
                   command=lambda: self._choose_dir(self.source_var)).grid(row=0, column=2)

        ttk.Label(top, text="Duplikate verschieben nach:").grid(row=1, column=0, sticky=tk.W)
        ttk.Entry(top, textvariable=self.dest_var, width=70).grid(
            row=1, column=1, sticky=tk.EW, padx=4)
        ttk.Button(top, text="Ordner wählen …",
                   command=lambda: self._choose_dir(self.dest_var)).grid(row=1, column=2)
        top.columnconfigure(1, weight=1)

        options = ttk.LabelFrame(self, text="Vergleichsmethode", padding=8)
        options.pack(fill=tk.X, padx=8)
        for column, mode in enumerate((MODE_FILE, MODE_PIXEL, MODE_PHASH)):
            ttk.Radiobutton(options, text=MODE_LABELS[mode], value=mode,
                            variable=self.mode_var,
                            command=self._update_threshold_state).grid(
                                row=0, column=column, sticky=tk.W, padx=4)
        ttk.Label(options, text="pHash-Schwellwert:").grid(row=1, column=0, sticky=tk.W, padx=4)
        self.threshold_scale = ttk.Scale(
            options, from_=0, to=40, orient=tk.HORIZONTAL,
            variable=self.threshold_var, command=lambda _v: self._update_threshold_label())
        self.threshold_scale.grid(row=1, column=1, sticky=tk.EW, padx=4)
        self.threshold_label = ttk.Label(options, width=28)
        self.threshold_label.grid(row=1, column=2, sticky=tk.W)
        options.columnconfigure(1, weight=1)
        ttk.Checkbutton(options, text="Unterordner mit einbeziehen",
                        variable=self.recursive_var).grid(row=2, column=0, sticky=tk.W, padx=4)
        ttk.Checkbutton(options, text="Ordnerstruktur beim Verschieben beibehalten",
                        variable=self.structure_var).grid(row=2, column=1, sticky=tk.W, padx=4)
        self._update_threshold_label()
        self._update_threshold_state()

        action = ttk.Frame(self, padding=8)
        action.pack(fill=tk.X)
        self.scan_button = ttk.Button(action, text="Suchen", command=self._start_scan)
        self.scan_button.pack(side=tk.LEFT)
        self.cancel_button = ttk.Button(action, text="Abbrechen",
                                        command=self._cancel_scan, state=tk.DISABLED)
        self.cancel_button.pack(side=tk.LEFT, padx=4)
        self.progress = ttk.Progressbar(action, mode="determinate")
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=12)

        middle = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        middle.pack(fill=tk.BOTH, expand=True, padx=8)

        tree_frame = ttk.Frame(middle)
        columns = ("pick", "group", "file", "folder", "size", "dims", "dist")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        headings = {"pick": "", "group": "Gruppe", "file": "Datei", "folder": "Ordner",
                    "size": "Größe", "dims": "Auflösung", "dist": "Abweichung"}
        widths = {"pick": 30, "group": 60, "file": 220, "folder": 260,
                  "size": 90, "dims": 100, "dist": 90}
        for name in columns:
            self.tree.heading(name, text=headings[name])
            self.tree.column(name, width=widths[name], anchor=tk.W)
        scroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.LEFT, fill=tk.Y)
        self.tree.tag_configure("even", background="#f0f0f0")
        self.tree.bind("<Button-1>", self._on_tree_click, add="+")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        middle.add(tree_frame, weight=4)

        side = ttk.Frame(middle, padding=8)
        self.preview_label = ttk.Label(side, text="Keine Vorschau", anchor=tk.CENTER)
        self.preview_label.pack(fill=tk.BOTH, expand=True)
        self.info_label = ttk.Label(side, text="", justify=tk.LEFT, wraplength=300)
        self.info_label.pack(fill=tk.X)
        middle.add(side, weight=1)

        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill=tk.X)
        ttk.Button(bottom, text="Duplikate automatisch auswählen",
                   command=self._auto_select).pack(side=tk.LEFT)
        ttk.Button(bottom, text="Auswahl aufheben",
                   command=self._clear_selection).pack(side=tk.LEFT, padx=4)
        self.move_button = ttk.Button(bottom, text="Ausgewählte verschieben …",
                                      command=self._start_move, state=tk.DISABLED)
        self.move_button.pack(side=tk.LEFT, padx=4)
        ttk.Label(self, textvariable=self.status_var, padding=(8, 0)).pack(fill=tk.X)

    def _update_threshold_label(self) -> None:
        value = self.threshold_var.get()
        hint = "nur identische" if value == 0 else ("strenger" if value < 10 else "großzügig")
        self.threshold_label.configure(text=f"{value} (0–40, {hint})")

    def _update_threshold_state(self) -> None:
        state = tk.NORMAL if self.mode_var.get() == MODE_PHASH else tk.DISABLED
        self.threshold_scale.configure(state=state)

    def _choose_dir(self, variable: tk.StringVar) -> None:
        selected = filedialog.askdirectory(parent=self)
        if selected:
            variable.set(selected)

    # ---------------------------------------------------------------- Scan
    def _start_scan(self) -> None:
        source = Path(self.source_var.get())
        if not source.is_dir():
            messagebox.showwarning("Ordner fehlt", "Bitte einen gültigen Bildordner wählen.",
                                   parent=self)
            return
        self.groups = []
        self.errors = []
        self.checked.clear()
        self.row_map.clear()
        self.tree.delete(*self.tree.get_children())
        self.cancel_event.clear()
        self.scan_button.configure(state=tk.DISABLED)
        self.cancel_button.configure(state=tk.NORMAL)
        self.move_button.configure(state=tk.DISABLED)
        self.progress.configure(value=0)
        mode = self.mode_var.get()
        threshold = int(self.threshold_var.get())
        recursive = self.recursive_var.get()

        def worker() -> None:
            try:
                groups, errors = find_duplicates(
                    source, recursive, mode, threshold,
                    progress=lambda done, total, label: self.events.put(
                        ("progress", done, total, label)),
                    cancel=self.cancel_event)
                self.events.put(("done", groups, errors))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        self.scan_thread = threading.Thread(target=worker, daemon=True)
        self.scan_thread.start()
        self.status_var.set("Suche läuft …")

    def _cancel_scan(self) -> None:
        self.cancel_event.set()
        self.status_var.set("Abbruch angefordert …")

    def _poll_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "progress":
                    _, done, total, label = event
                    self.progress.configure(maximum=max(total, 1), value=done)
                    self.status_var.set(label)
                elif kind == "done":
                    self._scan_finished(event[1], event[2])
                elif kind == "move_progress":
                    _, done, total = event
                    self.progress.configure(maximum=max(total, 1), value=done)
                    self.status_var.set(f"Verschiebe {done} von {total} …")
                elif kind == "move_done":
                    self._move_finished(event[1], event[2])
                elif kind == "error":
                    self._scan_aborted(event[1])
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def _scan_aborted(self, message: str) -> None:
        self.scan_button.configure(state=tk.NORMAL)
        self.cancel_button.configure(state=tk.DISABLED)
        self.status_var.set("Fehler bei der Suche.")
        messagebox.showerror("Fehler", message, parent=self)

    def _scan_finished(self, groups: list[DuplicateGroup], errors: list[ImageInfo]) -> None:
        self.scan_button.configure(state=tk.NORMAL)
        self.cancel_button.configure(state=tk.DISABLED)
        self.groups = groups
        self.errors = errors
        self._rebuild_tree()
        self._auto_select()
        duplicates = sum(len(group.items) - 1 for group in groups)
        self.status_var.set(
            f"{len(groups)} Gruppen mit {duplicates} Duplikaten gefunden"
            + (f" – {len(errors)} Dateien konnten nicht gelesen werden." if errors else "."))
        if errors:
            messagebox.showwarning(
                "Nicht lesbare Dateien",
                f"{len(errors)} Dateien konnten nicht gelesen werden:\n"
                + "\n".join(f"{info.path.name}: {info.error}" for info in errors[:10]),
                parent=self)

    # --------------------------------------------------------------- Ergebnisliste
    def _rebuild_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.row_map.clear()
        for group_index, group in enumerate(self.groups):
            for item_index, info in enumerate(group.items):
                iid = f"g{group_index}i{item_index}"
                self.row_map[iid] = (group_index, item_index)
                self.tree.insert("", tk.END, iid=iid, values=(
                    CHECKED if iid in self.checked else UNCHECKED,
                    group.number,
                    info.path.name,
                    str(info.path.parent),
                    format_size(info.size_bytes),
                    f"{info.width}×{info.height}" if info.width else "–",
                    group.max_distance if self.mode_var.get() == MODE_PHASH else "",
                ), tags=("even" if group_index % 2 else "odd",))

    def _on_tree_click(self, event) -> None:
        column = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if column == "#1" and row in self.row_map:
            self._toggle(row)
            return "break"

    def _toggle(self, iid: str) -> None:
        if iid in self.checked:
            self.checked.discard(iid)
        else:
            self.checked.add(iid)
        self.tree.set(iid, "pick", CHECKED if iid in self.checked else UNCHECKED)
        self._update_move_state()

    def _auto_select(self) -> None:
        """Pro Gruppe das beste Original behalten (höchste Auflösung, dann Dateigröße)."""
        self.checked.clear()
        for group_index, group in enumerate(self.groups):
            if len(group.items) < 2:
                continue
            keep = max(range(len(group.items)),
                       key=lambda i: (group.items[i].width * group.items[i].height,
                                      group.items[i].size_bytes))
            for item_index in range(len(group.items)):
                if item_index != keep:
                    self.checked.add(f"g{group_index}i{item_index}")
        self._rebuild_tree()
        self._update_move_state()

    def _clear_selection(self) -> None:
        self.checked.clear()
        self._rebuild_tree()
        self._update_move_state()

    def _update_move_state(self) -> None:
        state = tk.NORMAL if self.checked else tk.DISABLED
        self.move_button.configure(state=state)

    def _on_select(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection or selection[0] not in self.row_map:
            return
        group_index, item_index = self.row_map[selection[0]]
        info = self.groups[group_index].items[item_index]
        try:
            with Image.open(info.path) as image:
                image.thumbnail((340, 340))
                self.preview_image = ImageTk.PhotoImage(image.copy())
            self.preview_label.configure(image=self.preview_image, text="")
        except Exception:
            self.preview_image = None
            self.preview_label.configure(image="", text="Keine Vorschau möglich")
        self.info_label.configure(text=(
            f"{info.path}\n\nGröße: {format_size(info.size_bytes)}\n"
            f"Auflösung: {info.width}×{info.height}\n"
            f"Gruppe: {self.groups[group_index].number}"))

    # ------------------------------------------------------------- Verschieben
    def _start_move(self) -> None:
        dest = Path(self.dest_var.get())
        if not self.dest_var.get():
            messagebox.showwarning("Zielordner fehlt",
                                   "Bitte einen Zielordner für die Duplikate wählen.",
                                   parent=self)
            return
        source = Path(self.source_var.get())
        try:
            dest.resolve().relative_to(source.resolve())
            inside = True
        except ValueError:
            inside = False
        if inside:
            messagebox.showwarning("Ungültiger Zielordner",
                                   "Der Zielordner darf nicht innerhalb des Bildordners liegen.",
                                   parent=self)
            return
        paths = [self.groups[g].items[i].path
                 for g, i in (self.row_map[iid] for iid in sorted(self.checked))]
        if not messagebox.askyesno(
                "Verschieben bestätigen",
                f"{len(paths)} Dateien nach\n{dest}\nverschieben?",
                parent=self):
            return
        self.move_button.configure(state=tk.DISABLED)
        self.scan_button.configure(state=tk.DISABLED)
        preserve = self.structure_var.get()

        def worker() -> None:
            moved, errors = move_files(
                paths, source, dest, preserve,
                progress=lambda done, total: self.events.put(("move_progress", done, total)))
            self.events.put(("move_done", moved, errors))

        threading.Thread(target=worker, daemon=True).start()

    def _move_finished(self, moved: list[tuple[Path, Path]], errors: list[str]) -> None:
        self.scan_button.configure(state=tk.NORMAL)
        moved_sources = {source for source, _target in moved}
        for group in self.groups:
            group.items = [info for info in group.items if info.path not in moved_sources]
        self.groups = [group for group in self.groups if len(group.items) > 1]
        self.checked.clear()
        self._rebuild_tree()
        self._update_move_state()
        self.status_var.set(f"{len(moved)} Dateien verschoben, {len(errors)} Fehler.")
        message = f"{len(moved)} Dateien wurden verschoben."
        if errors:
            message += "\n\nFehler:\n" + "\n".join(errors[:10])
        messagebox.showinfo("Verschieben abgeschlossen", message, parent=self)

    def _on_close(self) -> None:
        self.cancel_event.set()
        self.destroy()


def main() -> None:
    app = App()
    app.mainloop()

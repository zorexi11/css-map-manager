"""Windows desktop entry point."""
import io
import queue
import tempfile
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from banana import Banana, MAPS, RANK_SORTS, SORTS, added_year, downloadable, screenshots
from favorites import Favorites
from installer import install
from steam import detect, installed_maps, launch_map, normal_cstrike

BG = "#485240"
PANEL = "#414a39"
FIELD = "#353d30"
EDGE = "#272e23"
LIGHT_EDGE = "#79836e"
TEXT = "#f3f1e6"
MUTED = "#c2cbb9"
ACCENT = "#e0ce78"
VIEWS = {"catalog": "Katalog", "ranking": "Rangliste", "favorites": "Favoriten"}


class App:
    def __init__(self, window, *, api=None, favorites_path=None):
        self.window = window
        window.title("CS:S Map Manager")
        window.geometry("1160x730")
        window.minsize(1000, 630)
        window.configure(bg=BG)
        self.api = api if api is not None else Banana()
        self.favorites = Favorites(favorites_path)
        self.view = "catalog"
        self.detail_key = ""
        self.stats_warning = ""
        self.view_sorts = {"catalog": tuple(SORTS), "ranking": tuple(RANK_SORTS)}
        self.sort_selection = {view: values[0] for view, values in self.view_sorts.items()}
        self.events = queue.Queue()
        self.busy = False
        self.installing = False
        self.job_done = None
        self.preview_timer = None
        self.photo = None
        self.preview_image = None
        self.image_index = 0
        self.images = []
        self.rows = {}
        self.profile = None
        self.categories = {"Alle Kategorien": MAPS}
        self.page, self.more = 1, False
        self.query = ("", MAPS, next(iter(SORTS)), None)
        self.steam_exe = None
        self.cstrike = None
        self.files = []
        self.setup_style()
        self.build()
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.after(50, self.poll)
        self.run("Steam-Bibliotheken suchen …", detect, self.started)

    def setup_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TEXT, font=("Tahoma", 9),
                        bordercolor=EDGE, lightcolor=LIGHT_EDGE, darkcolor=EDGE,
                        selectbackground="#6a765a", selectforeground=TEXT, focuscolor=ACCENT)
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Panel.TLabel", background=PANEL)
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Title.TLabel", font=("Tahoma", 17, "bold"))
        style.configure("Mark.TLabel", background=FIELD, foreground=ACCENT, font=("Tahoma", 12, "bold"),
                        padding=(9, 5), relief="sunken", borderwidth=1)
        style.configure("Map.TLabel", background=PANEL, font=("Tahoma", 14, "bold"))
        style.configure("Stats.TLabel", background=PANEL, foreground=ACCENT, font=("Tahoma", 9, "bold"))
        style.configure("TButton", padding=(10, 5), background="#505c48", borderwidth=1, relief="raised")
        style.map("TButton", background=[("pressed", FIELD), ("active", "#626e56")],
                  relief=[("pressed", "sunken")], foreground=[("disabled", "#a3ab9b")])
        style.configure("ActiveView.TButton", background=FIELD, foreground=ACCENT, relief="sunken")
        style.map("ActiveView.TButton", background=[("active", FIELD)], relief=[("active", "sunken")],
                  foreground=[("disabled", ACCENT)])
        style.configure("Accent.TButton", background="#687557", foreground="#fff2ac")
        style.map("Accent.TButton", background=[("disabled", "#485044"), ("pressed", FIELD),
                                                ("active", "#758362")],
                  foreground=[("disabled", "#aeb4a3")])
        style.configure("TEntry", fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT, padding=5)
        style.configure("TCombobox", fieldbackground=FIELD, arrowcolor=TEXT, padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)])
        self.window.option_add("*TCombobox*Listbox.background", FIELD)
        self.window.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.window.option_add("*TCombobox*Listbox.selectBackground", "#6a765a")
        self.window.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        style.configure("TNotebook", background=BG, borderwidth=1)
        style.configure("TNotebook.Tab", padding=(14, 6), background=PANEL)
        style.map("TNotebook.Tab", background=[("selected", "#59664f")], foreground=[("selected", ACCENT)])
        style.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT,
                        rowheight=24, borderwidth=1, relief="sunken")
        style.configure("Treeview.Heading", background="#545f4b", foreground=TEXT, padding=(4, 5))
        style.map("Treeview", background=[("selected", "#6a7658")], foreground=[("selected", "#fff6ca")])
        style.configure("Vertical.TScrollbar", background="#59644d", troughcolor=FIELD, arrowcolor=MUTED)
        style.configure("Horizontal.TProgressbar", troughcolor=FIELD, background=ACCENT,
                        borderwidth=1, thickness=9)

    def build(self):
        body = ttk.Frame(self.window, padding=(13, 10, 13, 9))
        body.pack(fill="both", expand=True)
        header = ttk.Frame(body)
        header.pack(fill="x", pady=(0, 7))
        ttk.Label(header, text="CS:S", style="Mark.TLabel").pack(side="left", padx=(0, 9))
        ttk.Label(header, text="Map Manager", style="Title.TLabel").pack(side="left")
        ttk.Button(header, text="Ordner wählen …", command=self.choose_folder).pack(side="right")
        ttk.Button(header, text="Steam suchen", command=self.redetect).pack(side="right", padx=7)
        self.path_label = ttk.Label(body, style="Muted.TLabel", text="CS:S-Ordner wird gesucht …")
        self.path_label.pack(fill="x", pady=(0, 10))
        self.tabs = ttk.Notebook(body)
        self.tabs.pack(fill="both", expand=True)
        online = ttk.Frame(self.tabs, padding=9)
        local = ttk.Frame(self.tabs, padding=9)
        self.tabs.add(online, text="GameBanana")
        self.tabs.add(local, text="Installierte Maps")
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self.refresh_local() if self.tabs.index("current") == 1 else None)

        views = ttk.Frame(online)
        views.pack(fill="x", pady=(0, 8))
        self.view_buttons = {}
        for view, name in VIEWS.items():
            button = ttk.Button(views, text=name, width=13, command=lambda value=view: self.change_view(value))
            button.pack(side="left", padx=(0, 4))
            self.view_buttons[view] = button
        self.filters = ttk.Frame(online)
        self.filters.pack(fill="x", pady=(0, 9))
        self.search = self.combo_text(self.filters, "Map suchen", width=24)
        self.search.bind("<Return>", lambda _: self.search_now())
        self.cat = self.combo_text(self.filters, "Kategorie", tuple(self.categories), 20)
        self.sort = self.combo_text(self.filters, "Sortierung", tuple(SORTS), 16)
        self.year = self.combo_text(self.filters, "Veröffentlicht bis", ("Alle Jahre", "2020", "2015", "2010", "2008", "2006"), 13)
        self.favorite_search = self.combo_text(self.filters, "Favoriten filtern", width=24)
        self.favorite_search.bind("<Return>", lambda _: self.search_now())
        self.search_button = ttk.Button(self.filters, text="Anwenden", command=self.search_now)
        self.layout_filters()

        content = ttk.Frame(online)
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=7, uniform="pane")
        content.columnconfigure(1, weight=5, uniform="pane")
        content.rowconfigure(0, weight=1)
        listing = ttk.Frame(content)
        listing.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.catalog = self.tree(listing, ("rank", "favorite", "name", "type", "year", "downloads", "likes"),
                                 ("#", "★", "Map", "Kategorie", "Jahr", "Downloads", "Likes"),
                                 (43, 28, 185, 116, 46, 84, 55))
        for column in ("rank", "favorite", "year", "downloads", "likes"):
            self.catalog.column(column, anchor="e" if column in ("downloads", "likes") else "center")
        self.catalog.column("name", stretch=False)
        self.catalog.tag_configure("alternate", background="#3c4536")
        self.catalog.configure(displaycolumns=("favorite", "name", "type", "year", "downloads", "likes"))
        self.catalog.bind("<Configure>", lambda _: self.fit_catalog())
        self.catalog.bind("<<TreeviewSelect>>", self.selection_changed)
        nav = ttk.Frame(listing)
        nav.pack(fill="x", pady=(8, 0))
        self.back = ttk.Button(nav, text="‹ Zurück", command=lambda: self.load_page(self.page - 1))
        self.back.pack(side="left")
        self.forward = ttk.Button(nav, text="Weiter ›", command=lambda: self.load_page(self.page + 1))
        self.forward.pack(side="right")
        self.page_label = ttk.Label(nav, text="Seite 1", anchor="center")
        self.page_label.pack(fill="x", expand=True)

        detail = ttk.Frame(content, style="Panel.TFrame", padding=9, relief="groove", borderwidth=2)
        detail.grid(row=0, column=1, sticky="nsew")
        self.title = ttk.Label(detail, text="Map auswählen", style="Map.TLabel", wraplength=450)
        self.title.pack(fill="x")
        self.byline = ttk.Label(detail, style="Panel.TLabel", foreground=MUTED)
        self.byline.pack(fill="x", pady=(2, 4))
        self.stats_line = ttk.Label(detail, style="Stats.TLabel")
        self.stats_line.pack(fill="x", pady=(0, 8))
        preview_holder = tk.Frame(detail, background=FIELD, height=160, relief="sunken", borderwidth=1)
        preview_holder.pack(fill="both", expand=True)
        self.preview = tk.Label(preview_holder, bg=FIELD, fg=MUTED, text="Screenshot-Vorschau", anchor="center")
        self.preview.place(x=0, y=0, relwidth=1, relheight=1)
        self.preview.bind("<Configure>", lambda _: self.paint_preview())
        gallery = ttk.Frame(detail, style="Panel.TFrame")
        gallery.pack(fill="x", pady=6)
        self.prev_image = ttk.Button(gallery, text="‹", width=3, command=lambda: self.show_image(self.image_index - 1))
        self.prev_image.pack(side="left")
        self.next_image = ttk.Button(gallery, text="›", width=3, command=lambda: self.show_image(self.image_index + 1))
        self.next_image.pack(side="left", padx=4)
        self.image_label = ttk.Label(gallery, style="Panel.TLabel")
        self.image_label.pack(side="left", padx=4)
        self.web = ttk.Button(gallery, text="Auf GameBanana", command=self.open_page)
        self.web.pack(side="right")
        self.favorite_button = ttk.Button(detail, text="☆  Favorit speichern", command=self.toggle_favorite)
        self.favorite_button.pack(fill="x", pady=(0, 3))
        self.file_choice = ttk.Combobox(detail, state="readonly")
        self.file_choice.pack(fill="x", pady=(4, 7))
        self.file_choice.bind("<<ComboboxSelected>>", lambda _: self.buttons())
        self.install_button = ttk.Button(detail, text="Download & installieren",
                                         style="Accent.TButton", command=self.start_install)
        self.install_button.pack(fill="x")

        local_bar = ttk.Frame(local)
        local_bar.pack(fill="x", pady=(0, 10))
        self.run_button = ttk.Button(local_bar, text="Map über Steam starten",
                                     style="Accent.TButton", command=self.launch)
        self.run_button.pack(side="left")
        ttk.Button(local_bar, text="Aktualisieren", command=self.refresh_local).pack(side="left", padx=8)
        ttk.Button(local_bar, text="Lokales Archiv installieren …", command=self.local_archive).pack(side="right")
        self.local_filter = ttk.Entry(local_bar, width=22)
        self.local_filter.pack(side="right", padx=8)
        ttk.Label(local_bar, text="Maps filtern").pack(side="right")
        self.local_filter.bind("<KeyRelease>", lambda _: self.refresh_local())
        self.local_tree = self.tree(local, ("name",), ("BSP-Map im maps-Ordner",), (460,))
        self.local_tree.bind("<<TreeviewSelect>>", lambda _: self.buttons())
        self.local_tree.bind("<Double-1>", lambda _: self.launch())

        self.progress = ttk.Progressbar(body, maximum=100, mode="determinate")
        self.progress.pack(fill="x", pady=(10, 3))
        self.status = ttk.Label(body, text="Bereit", style="Muted.TLabel", wraplength=930)
        self.status.pack(fill="x")
        self.buttons()

    def combo_text(self, parent, label, values=None, width=18):
        group = ttk.Frame(parent)
        ttk.Label(group, text=label, style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
        if values:
            widget = ttk.Combobox(group, state="readonly", values=values, width=width)
            widget.current(0)
        else:
            widget = ttk.Entry(group, width=width)
        widget.pack(fill="x")
        return widget

    def layout_filters(self):
        for child in self.filters.winfo_children():
            child.pack_forget()
        if self.view == "favorites":
            widgets = (self.favorite_search,)
        elif self.view == "ranking":
            widgets = (self.sort, self.cat, self.year)
        else:
            widgets = (self.search, self.cat, self.sort, self.year)
        for widget in widgets:
            widget.master.pack(side="left", fill="x", padx=(0, 8))
        self.search_button.configure(text="Filtern" if self.view == "favorites" else "Anwenden")
        self.search_button.pack(side="left", anchor="s")

    def tree(self, parent, columns, headers, widths):
        box = ttk.Frame(parent)
        box.pack(fill="both", expand=True)
        tree = ttk.Treeview(box, columns=columns, show="headings", selectmode="browse")
        scroll = ttk.Scrollbar(box, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        for col, heading, width in zip(columns, headers, widths):
            tree.heading(col, text=heading)
            tree.column(col, width=width, stretch=col == "name")
        return tree

    def fit_catalog(self):
        fixed = sum(self.catalog.column(col, "width") for col in self.catalog["displaycolumns"] if col != "name")
        self.catalog.column("name", width=max(90, self.catalog.winfo_width() - fixed - 4))

    def run(self, status, work, done, *, installing=False, failed=None):
        if self.busy:
            return
        self.busy = True
        self.installing = installing
        self.job_done = done
        self.job_failed = failed
        self.progress.configure(value=0)
        self.status.configure(text=status)
        self.buttons()

        def worker():
            try:
                self.events.put(("result", work()))
            except Exception as error:
                self.events.put(("error", str(error) or type(error).__name__))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                count, total = value
                self.progress.configure(value=(100 * count / total if total else 0))
                self.status.configure(text=f"Download … {size_text(count)} / {size_text(total) if total else '?'}")
            elif kind == "status":
                self.status.configure(text=value)
            else:
                was_installing = self.installing
                self.busy, self.installing = False, False
                self.buttons()
                if kind == "error":
                    self.progress.configure(value=0)
                    self.status.configure(text=f"Fehler · {value.replace(chr(10), ' ')[:195]}")
                    if was_installing:
                        messagebox.showerror("Installation fehlgeschlagen", value, parent=self.window)
                    elif self.job_failed:
                        self.job_failed()
                else:
                    self.status.configure(text="Bereit")
                    self.job_done(value)
        self.window.after(50, self.poll)

    def started(self, result):
        self.detected(result)
        self.run("GameBanana-Kategorien laden …", self.api.categories, self.got_categories)
        self.window.after(150, self.first_page)

    def first_page(self):
        if self.busy:
            self.window.after(150, self.first_page)
        elif not self.rows:
            self.search_now()

    def got_categories(self, categories):
        self.categories.update(categories)
        self.cat.configure(values=tuple(self.categories))

    def detected(self, result):
        folders, self.steam_exe = result
        if folders:
            self.set_folder(folders[0])
        else:
            self.status.configure(text="CS:S nicht automatisch gefunden. Verwende „Ordner wählen …“.")
            if self.cstrike is None:
                self.path_label.configure(text="Kein CS:S-Ordner gewählt")

    def redetect(self):
        self.run("Steam-Bibliotheken suchen …", detect, self.detected)

    def choose_folder(self):
        if self.installing:
            return
        selected = filedialog.askdirectory(parent=self.window, title="CS:S-Spielordner oder cstrike wählen")
        if selected:
            try:
                self.set_folder(normal_cstrike(Path(selected)))
            except (ValueError, OSError) as error:
                messagebox.showerror("Ordner nicht erkannt", str(error), parent=self.window)

    def set_folder(self, path):
        self.cstrike = path
        self.path_label.configure(text=str(path))
        self.refresh_local()

    def search_now(self):
        if self.busy:
            return
        if self.view == "favorites":
            self.show_favorites()
            return
        term = self.search.get().strip() if self.view == "catalog" else ""
        year = self.year.get()
        query = (term, self.categories[self.cat.get()], self.sort.get(), int(year) if year.isdigit() else None)
        self.load_page(1, query)

    def change_view(self, view):
        if view == self.view or self.busy:
            return
        if self.view != "favorites":
            self.sort_selection[self.view] = self.sort.get()
        self.view = view
        self.more = False
        self.page = 1
        if view != "favorites":
            self.sort.configure(values=self.view_sorts[view])
            self.sort.set(self.sort_selection[view])
        columns = ("favorite", "name", "type", "year", "downloads", "likes")
        self.catalog.configure(displaycolumns=("rank", *columns) if view == "ranking" else columns)
        self.fit_catalog()
        self.layout_filters()
        self.show_rows([])
        self.page_label.configure(text="")
        self.search_now()

    def show_favorites(self):
        favorites = self.favorites.matching(self.favorite_search.get().strip())
        self.show_rows(favorites)
        self.page_label.configure(text=f"{len(favorites)} Favoriten")
        self.status.configure(text=self.favorites.load_error or (
            "Zuletzt gespeicherte Kennzahlen. Map auswählen, um die Details zu laden." if favorites else
            "Keine Favoriten passen zum Filter." if self.favorites.rows else
            "Speichere Maps über den Stern im Katalog."
        ))

    def load_page(self, number, query=None):
        if self.busy or number < 1:
            return
        query = query or self.query
        self.run(f"GameBanana · Seite {number} laden …",
                 lambda: self.api.browse(*query, number),
                 lambda result: self.got_page(result, query, number))

    def got_page(self, result, query, number):
        rows, self.more, self.stats_warning = result
        self.query, self.page = query, number
        self.show_rows(rows, select_first=not self.stats_warning)
        self.page_label.configure(text=f"Seite {number} · {len(rows)} Maps"
                                  + (" · Statistik teilweise verfügbar" if self.stats_warning else ""))
        if query[0]:
            self.status.configure(text="Suche nach Relevanz. Kategorie und Jahr filtern die jeweilige Ergebnisseite."
                                  if rows else "Auf dieser Suchseite passt keine Map zu den Filtern. Weitere Seite möglich." if self.more
                                  else "Keine passenden Maps gefunden.")
        elif not rows:
            self.status.configure(text="Auf dieser Seite gibt es keine Maps für den gewählten Jahresfilter.")
        elif self.view == "ranking":
            self.status.configure(text=f"GameBanana-Rang nach {query[2]}. Jahresfilter kann Plätze ausblenden.")
        if self.stats_warning:
            self.status.configure(text=self.stats_warning)

    def show_rows(self, rows, *, select_first=False):
        self.rows = {str(row["_idRow"]): row for row in rows}
        self.catalog.delete(*self.catalog.get_children())
        self.reset_detail()
        for index, (key, row) in enumerate(self.rows.items()):
            self.catalog.insert("", "end", iid=key, values=self.row_values(key, row),
                                tags=("alternate",) if index % 2 else ())
        self.buttons()
        if self.rows and select_first:
            self.catalog.selection_set(next(iter(self.rows)))

    def row_values(self, key, row):
        category = (row.get("_aSubCategory") or {}).get("_sName") or "Maps"
        return (row.get("rank", ""), "★" if key in self.favorites.rows else "", row["_sName"], category,
                added_year(row) or "—",
                count_text(row.get("_nDownloadCount")), count_text(row.get("_nLikeCount")))

    def reset_detail(self):
        self.profile = None
        self.detail_key = ""
        self.files = []
        self.file_choice.set("")
        self.file_choice.configure(values=())
        self.images = []
        self.image_label.configure(text="")
        self.image_index = 0
        self.title.configure(text="Map auswählen")
        self.byline.configure(text="")
        self.stats_line.configure(text="")
        self.clear_preview("Screenshot-Vorschau")

    def selected_id(self):
        return next(iter(self.catalog.selection()), "")

    def selection_changed(self, _=None):
        if self.preview_timer:
            self.window.after_cancel(self.preview_timer)
            self.preview_timer = None
        key = self.selected_id()
        if key and key != self.detail_key:
            self.preview_timer = self.window.after(180, lambda: self.load_details(key))
        elif not key and self.detail_key:
            self.reset_detail()
        self.buttons()

    def load_details(self, key):
        self.preview_timer = None
        if key != self.selected_id() or key not in self.rows:
            return
        if self.busy:
            if not self.installing:
                self.preview_timer = self.window.after(140, lambda: self.load_details(key))
            return
        self.reset_detail()
        self.detail_key = key
        row = self.rows[key]
        self.title.configure(text=row["_sName"])
        author = (row.get("_aSubmitter") or {}).get("_sName") or "Unbekannt"
        year = added_year(row) or "—"
        self.byline.configure(text=f"{author}  ·  {year}")
        self.show_stats(row)
        self.clear_preview("Details werden geladen …")
        self.run("Map-Details laden …", lambda: self.api.profile(int(key)),
                 lambda result: self.got_details(key, result), failed=lambda: self.detail_failed(key))

    def detail_failed(self, key):
        if key == self.selected_id():
            self.clear_preview("Map-Details derzeit nicht verfügbar")

    def got_details(self, key, row):
        if key != self.selected_id():
            return
        self.profile = row
        catalog_row = self.rows[key]
        for field in ("_nDownloadCount", "_nLikeCount", "_nViewCount"):
            if type(row.get(field)) is int:
                catalog_row[field] = row[field]
        self.catalog.item(key, values=self.row_values(key, catalog_row))
        self.show_stats(catalog_row)
        self.files = sorted((f for f in (row.get("_aFiles") or ()) if downloadable(f)),
                            key=lambda f: bool(f.get("_bIsArchived")))
        options = [f"{f['_sFile']}   ·   {size_text(f.get('_nFilesize') or 0)}"
                   + ("   ·   Archiviert" if f.get("_bIsArchived") else "") for f in self.files]
        self.file_choice.configure(values=options)
        if options:
            self.file_choice.current(0)
        else:
            self.file_choice.set("Keine automatisch installierbare Datei")
        self.images = screenshots(row)
        if self.images:
            self.show_image(0)
        else:
            self.clear_preview("Kein Screenshot verfügbar")
        self.buttons()

    def show_stats(self, row):
        fields = (("_nDownloadCount", "Downloads"), ("_nLikeCount", "Likes"), ("_nViewCount", "Aufrufe"))
        self.stats_line.configure(text="   ·   ".join(
            f"{count_text(row.get(key))} {label}" for key, label in fields if type(row.get(key)) is int))

    def toggle_favorite(self):
        key = self.selected_id()
        if key not in self.rows or self.installing:
            return
        try:
            added = self.favorites.toggle(self.rows[key])
        except (OSError, ValueError) as error:
            messagebox.showerror("Favorit konnte nicht gespeichert werden", str(error), parent=self.window)
            return
        if self.view == "favorites" and not added:
            self.show_favorites()
        else:
            self.catalog.item(key, values=self.row_values(key, self.rows[key]))
        self.status.configure(text="Favorit gespeichert." if added else "Aus den Favoriten entfernt.")
        self.buttons()

    def clear_preview(self, text):
        self.preview_image = None
        self.photo = None
        self.preview.configure(image="", text=text)

    def show_image(self, index):
        if self.busy or not 0 <= index < len(self.images):
            return
        self.image_index = index
        key, url = self.selected_id(), self.images[index]
        self.image_label.configure(text=f"{index + 1} / {len(self.images)}")
        self.clear_preview("Screenshot wird geladen …")

        def get_image():
            try:
                data = self.api.picture(url)
                with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF"]) as image:
                    if image.width * image.height > 20_000_000:
                        raise ValueError("Screenshot ist zu groß.")
                    return ImageOps.exif_transpose(image).convert("RGB")
            except (ValueError, OSError, Image.DecompressionBombError) as error:
                return str(error)

        def ready(result):
            if key == self.selected_id():
                if isinstance(result, str):
                    self.clear_preview("Screenshot nicht verfügbar")
                    self.status.configure(text=f"Screenshot · {result}")
                else:
                    self.preview_image = result
                    self.paint_preview()

        self.run("Screenshot laden …", get_image, ready)

    def paint_preview(self):
        if self.preview_image is None:
            return
        width, height = self.preview.winfo_width(), self.preview.winfo_height()
        if width < 9 or height < 9:
            return
        # Update a fixed-size image holder without changing its requested geometry.
        image = ImageOps.contain(self.preview_image, (width - 6, height - 6))
        self.photo = ImageTk.PhotoImage(image)
        self.preview.configure(image=self.photo, text="")

    def buttons(self):
        def set_state(widget, enabled):
            widget.state(["!disabled" if enabled else "disabled"])
        key = self.selected_id()
        has_profile = self.profile and str(self.profile["_idRow"]) == key
        idle = not self.busy
        for view, button in self.view_buttons.items():
            button.configure(style="ActiveView.TButton" if view == self.view else "TButton")
            set_state(button, idle and view != self.view)
        self.view_buttons["favorites"].configure(text=f"Favoriten ({len(self.favorites.rows)})")
        set_state(self.search_button, idle)
        set_state(self.back, idle and self.view != "favorites" and self.page > 1)
        set_state(self.forward, idle and self.view != "favorites" and self.more)
        set_state(self.web, bool(key))
        self.favorite_button.configure(text="★  Favorit entfernen" if key in self.favorites.rows
                                       else "☆  Favorit speichern")
        set_state(self.favorite_button, bool(key) and not self.installing)
        set_state(self.prev_image, idle and has_profile and self.image_index > 0)
        set_state(self.next_image, idle and has_profile and self.image_index + 1 < len(self.images))
        set_state(self.install_button, idle and has_profile and self.cstrike and self.files
                  and self.file_choice.current() >= 0)
        set_state(self.run_button, idle and self.cstrike and bool(self.local_tree.selection()))

    def open_page(self):
        key = self.selected_id()
        if key in self.rows and key.isdecimal():
            webbrowser.open(f"https://gamebanana.com/mods/{key}")

    def start_install(self):
        if not self.cstrike or self.busy or not self.profile:
            return
        index = self.file_choice.current()
        if index < 0 or str(self.profile["_idRow"]) != self.selected_id():
            return
        entry, root = self.files[index], self.cstrike

        def work():
            with tempfile.TemporaryDirectory(prefix="css-map-download-") as folder:
                archive = Path(folder) / ("download" + Path(entry["_sFile"]).suffix.lower())
                self.api.download(entry, archive, lambda *values: self.events.put(("progress", values)))
                return install(archive, entry["_sFile"], root, self.install_status)

        self.run("Download wird vorbereitet …", work, self.installed, installing=True)

    def local_archive(self):
        if self.busy:
            return
        if not self.cstrike:
            self.choose_folder()
            if not self.cstrike:
                return
        selected = filedialog.askopenfilename(parent=self.window, title="Map-Paket öffnen",
                                               filetypes=[("Map-Pakete", "*.zip *.rar *.7z *.bsp")])
        if selected:
            source, root = Path(selected), self.cstrike
            self.run("Lokales Paket prüfen …", lambda: install(source, source.name, root, self.install_status),
                     self.installed, installing=True)

    def install_status(self, text):
        self.events.put(("status", text))

    def installed(self, result):
        names, written, identical, ignored = result
        self.tabs.select(1)
        self.local_filter.delete(0, tk.END)
        self.refresh_local()
        if names and self.local_tree.exists(names[0]):
            self.local_tree.selection_set(names[0])
            self.local_tree.see(names[0])
        self.progress.configure(value=100)
        self.status.configure(text=f"{', '.join(names)[:180]} · {written} neu, {identical} bereits identisch, "
                                   f"{ignored} ignoriert.")
        self.buttons()
        if self.selected_id() and (not self.profile or str(self.profile["_idRow"]) != self.selected_id()):
            self.selection_changed()

    def refresh_local(self):
        selected = next(iter(self.local_tree.selection()), "")
        self.local_tree.delete(*self.local_tree.get_children())
        if self.cstrike:
            try:
                term = self.local_filter.get().strip().casefold()
                for name in installed_maps(self.cstrike):
                    if term in name.casefold():
                        self.local_tree.insert("", "end", iid=name, values=(name,))
            except (ValueError, OSError) as error:
                self.status.configure(text=f"Maps konnten nicht gelesen werden · {error}")
        if selected and self.local_tree.exists(selected):
            self.local_tree.selection_set(selected)
        self.buttons()

    def launch(self):
        selection = self.local_tree.selection()
        if self.cstrike and selection and not self.busy:
            try:
                launch_map(self.steam_exe, self.cstrike, selection[0])
                self.status.configure(text=f"Steam-Start mit +map {selection[0]} angefordert.")
            except (ValueError, OSError) as error:
                messagebox.showerror("Steam-Start fehlgeschlagen", str(error), parent=self.window)

    def close(self):
        if self.installing:
            messagebox.showinfo("Installation läuft", "Bitte warte, bis Download und Installation abgeschlossen sind.",
                                parent=self.window)
        else:
            self.window.destroy()


def size_text(count):
    return f"{count / 1024**2:.1f} MB" if count >= 1024**2 else f"{count / 1024:.0f} KB"


def count_text(count):
    return f"{count:,}".replace(",", ".") if type(count) is int else "—"


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()

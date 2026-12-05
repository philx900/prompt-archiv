import customtkinter as ctk
from tkinter import filedialog, messagebox
from contextlib import contextmanager
import json
import os
import sys
import base64
import threading
import sqlite3
import shutil
import math
import re
import difflib
import uuid
import zipfile
import tempfile
import logging
import hashlib
import hmac
from PIL import Image, ImageOps
from datetime import datetime
from fpdf import FPDF

# Grundeinstellungen
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


@contextmanager
def db_connection(db_path):
    """Öffnet eine SQLite-Verbindung mit automatischem Commit, Rollback und Close."""
    conn = sqlite3.connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def resolve_path(base_dir, path):
    """Wandelt relative Pfade anhand des aktuellen Programmordners in volle Pfade um."""
    if not path:
        return ""
    if os.path.isabs(path):
        return path
    return os.path.join(base_dir, path)


def load_thumbnail(abs_path, max_size=(360, 360), display_size=(180, 180)):
    """Lädt ein Bild speicherschonend, dreht per EXIF korrekt und erhält das Seitenverhältnis."""
    with Image.open(abs_path) as img:
        img = ImageOps.exif_transpose(img)
        if img.format == "JPEG":
            try:
                img.draft("RGB", max_size)
            except Exception:
                pass
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
        thumb = img.copy()

    w, h = thumb.size
    scale = min(display_size[0] / max(w, 1), display_size[1] / max(h, 1))
    size = (max(1, int(w * scale)), max(1, int(h * scale)))
    return ctk.CTkImage(light_image=thumb, dark_image=thumb, size=size)


def safe_pdf_text(text):
    """Fallback-Bereinigung für Latin-1, falls keine Unicode-TTF geladen werden konnte."""
    if not text:
        return ""
    replacements = {
        "„": '"', "“": '"', "”": '"', "‚": "'", "‘": "'", "’": "'",
        "–": "-", "—": "-", "…": "...", "•": "-"
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text.encode("latin-1", "replace").decode("latin-1")


def extract_prompt_from_image(image_path):
    """Liest Prompt-Metadaten aus Fooocus-, A1111/Forge- oder ComfyUI-Bildern aus."""
    prompt_text = ""
    notes_text = ""

    try:
        with Image.open(image_path) as img:
            info = img.info or {}

            # 1. Fooocus (JSON im Feld "Comment" oder "parameters")
            comment_raw = info.get("Comment")
            if comment_raw:
                try:
                    data = json.loads(comment_raw) if isinstance(comment_raw, str) else comment_raw
                    if isinstance(data, dict) and data.get("prompt"):
                        prompt_text = str(data.get("prompt", "")).strip()
                        extra = []
                        if data.get("negative_prompt"):
                            extra.append(f"Negative: {data['negative_prompt']}")
                        if data.get("base_model"):
                            extra.append(f"Model: {data['base_model']}")
                        if data.get("styles"):
                            extra.append(f"Styles: {', '.join(map(str, data['styles']))}")
                        notes_text = "\n".join(extra)
                        return prompt_text, notes_text
                except Exception:
                    pass

            # 2. Automatic1111 / Forge / SD WebUI ("parameters")
            params = info.get("parameters")
            if isinstance(params, str) and params.strip():
                if "Negative prompt:" in params:
                    pos, rest = params.split("Negative prompt:", 1)
                    prompt_text = pos.strip()
                    notes_text = "Negative prompt:" + rest.strip()
                elif "\nSteps:" in params:
                    pos, rest = params.split("\nSteps:", 1)
                    prompt_text = pos.strip()
                    notes_text = "Steps:" + rest.strip()
                else:
                    prompt_text = params.strip()
                return prompt_text, notes_text

            # 3. ComfyUI ("prompt" als JSON-Workflow)
            comfy_raw = info.get("prompt")
            if isinstance(comfy_raw, str) and comfy_raw.strip().startswith("{"):
                try:
                    workflow = json.loads(comfy_raw)
                    if isinstance(workflow, dict):
                        found_texts = []
                        for node in workflow.values():
                            if not isinstance(node, dict):
                                continue
                            ctype = str(node.get("class_type", ""))
                            inputs = node.get("inputs", {})
                            if isinstance(inputs, dict) and ("CLIPTextEncode" in ctype or "Text" in ctype):
                                txt = inputs.get("text")
                                if isinstance(txt, str) and txt.strip():
                                    found_texts.append(txt.strip())
                        if found_texts:
                            prompt_text = found_texts[0]
                            if len(found_texts) > 1:
                                notes_text = "Weitere Text-Nodes:\n" + "\n---\n".join(found_texts[1:])
                            return prompt_text, notes_text
                except Exception:
                    pass
    except Exception as e:
        logging.warning("Metadaten konnten nicht aus %s gelesen werden: %s", image_path, e)

    return prompt_text, notes_text


# ==========================================
# HAUPTPROGRAMM (PROMPT ARCHIV)
# ==========================================
class PromptArchivApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # VERSION Alpha 2
        self.version = "Alpha 2"
        self.title(f"Prompt & Bild Archiv - {self.version}")
        self.geometry("1300x900")

        # Dynamischen Basis-Pfad finden (Wichtig für die .exe!)
        if getattr(sys, 'frozen', False):
            self.data_path = os.path.dirname(sys.executable)
            self.asset_path = sys._MEIPASS
        else:
            self.data_path = os.path.dirname(os.path.abspath(__file__))
            self.asset_path = self.data_path

        # Logging in app.log einrichten
        logging.basicConfig(
            filename=os.path.join(self.data_path, "app.log"),
            level=logging.WARNING,
            format="%(asctime)s [%(levelname)s] %(message)s",
            encoding="utf-8"
        )

        self.db_path = os.path.join(self.data_path, "prompt_archiv.db")
        self.export_folder = os.path.join(self.data_path, "Archiv_Bilder")
        self.lora_folder = os.path.join(self.data_path, "LoRA_Alben")

        os.makedirs(self.export_folder, exist_ok=True)
        os.makedirs(self.lora_folder, exist_ok=True)

        self.init_and_upgrade_database()
        self.migrate_to_relative_paths()

        self.current_category_filter = None
        self.current_page = 1
        self.items_per_page = 100
        self.current_lora_album_id = None

        # Tresor (passwortgeschützter Bereich)
        self.vault_unlocked = False
        self.vault_page = 1
        self.vault_selected = {}

        # Tracking für die Massenverarbeitung
        self.selected_entries = {}

        # Logo Laden
        self.logo_img_small = None
        self.logo_img_large = None

        possible_names = ["logo.jpg", "logo.jpg.jpg", "logo.png", "logo.jpeg"]
        self.logo_path = None

        for name in possible_names:
            path_in_exe = os.path.join(self.asset_path, name)
            path_next_to_exe = os.path.join(self.data_path, name)

            if os.path.exists(path_in_exe):
                self.logo_path = path_in_exe
                break
            elif os.path.exists(path_next_to_exe):
                self.logo_path = path_next_to_exe
                break

        if self.logo_path:
            try:
                with Image.open(self.logo_path) as pil_raw:
                    pil_image = ImageOps.exif_transpose(pil_raw).convert("RGBA")

                img_small = pil_image.copy()
                img_small.thumbnail((150, 150), Image.Resampling.LANCZOS)
                self.logo_img_small = ctk.CTkImage(light_image=img_small, dark_image=img_small, size=(55, 55))

                img_large = pil_image.copy()
                img_large.thumbnail((600, 600), Image.Resampling.LANCZOS)
                self.logo_img_large = ctk.CTkImage(light_image=img_large, dark_image=img_large, size=(300, 300))
            except Exception as e:
                logging.warning("Logo konnte nicht geladen werden: %s", e)

        self.title_label = ctk.CTkLabel(
            self,
            text=f" PROMPT ARCHIV | {self.version}",
            image=self.logo_img_small,
            compound="left",
            font=("Arial", 28, "bold"),
            text_color="#60a5fa"
        )
        self.title_label.pack(pady=(20, 10))

        self.tabview = ctk.CTkTabview(self, command=self.on_tab_change)
        self.tabview.pack(fill="both", expand=True, padx=20, pady=10)

        self.tab_home = self.tabview.add("Home")
        self.tab_galerie = self.tabview.add("Galerie")
        self.tab_neu = self.tabview.add("Neuer Eintrag")
        self.tab_creator = self.tabview.add("Prompt Creator")
        self.tab_lora = self.tabview.add("LoRA Training")
        self.tab_tresor = self.tabview.add("Tresor")
        self.tab_system = self.tabview.add("System & Import")

        self.setup_home_tab()
        self.setup_gallery_tab()
        self.setup_add_tab()
        self.setup_creator_tab()
        self.setup_lora_tab()
        self.setup_vault_tab()
        self.setup_system_tab()

        self.load_gallery()
        self.tabview.set("Home")

    def init_and_upgrade_database(self):
        with db_connection(self.db_path) as conn:
            cursor = conn.cursor()

            cursor.execute('''CREATE TABLE IF NOT EXISTS entries (
                                id TEXT PRIMARY KEY,
                                prompt TEXT,
                                notes TEXT,
                                date TEXT,
                                image_path TEXT,
                                category TEXT DEFAULT '')''')

            try:
                cursor.execute("ALTER TABLE entries ADD COLUMN category TEXT DEFAULT ''")
            except sqlite3.OperationalError:
                pass

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_entries_category ON entries(category)")
            cursor.execute("CREATE TABLE IF NOT EXISTS category_list (name TEXT PRIMARY KEY)")
            cursor.execute("CREATE TABLE IF NOT EXISTS custom_creator_opts (category TEXT, option_text TEXT)")
            cursor.execute("CREATE TABLE IF NOT EXISTS lora_albums (id TEXT PRIMARY KEY, name TEXT)")
            cursor.execute("CREATE TABLE IF NOT EXISTS lora_images (id TEXT PRIMARY KEY, album_id TEXT, image_path TEXT)")

            # Tresor: Markierung für geschützte Einträge + Einstellungen (Passwort-Hash)
            try:
                cursor.execute("ALTER TABLE entries ADD COLUMN is_vault INTEGER DEFAULT 0")
            except sqlite3.OperationalError:
                pass
            cursor.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")

    def migrate_to_relative_paths(self):
        """Wandelt alte feste Pfade (z. B. I:\\... oder L:\\...) einmalig in portable relative Pfade um."""
        with db_connection(self.db_path) as conn:
            c = conn.cursor()

            c.execute("SELECT id, image_path FROM entries WHERE image_path IS NOT NULL AND image_path != ''")
            for eid, old_path in c.fetchall():
                if os.path.isabs(old_path):
                    filename = os.path.basename(old_path)
                    rel_path = os.path.join("Archiv_Bilder", filename)
                    if os.path.exists(os.path.join(self.data_path, rel_path)):
                        c.execute("UPDATE entries SET image_path = ? WHERE id = ?", (rel_path, eid))

            c.execute("SELECT id, album_id, image_path FROM lora_images WHERE image_path IS NOT NULL AND image_path != ''")
            for iid, aid, old_path in c.fetchall():
                if os.path.isabs(old_path):
                    filename = os.path.basename(old_path)
                    rel_path = os.path.join("LoRA_Alben", aid, filename)
                    if os.path.exists(os.path.join(self.data_path, rel_path)):
                        c.execute("UPDATE lora_images SET image_path = ? WHERE id = ?", (rel_path, iid))

    # ==========================================
    # MODUL 0: HOME SCREEN
    # ==========================================
    def setup_home_tab(self):
        home_container = ctk.CTkFrame(self.tab_home, fg_color="transparent")
        home_container.pack(expand=True)

        if self.logo_img_large:
            logo_label = ctk.CTkLabel(home_container, text="", image=self.logo_img_large)
            logo_label.pack(pady=(0, 20))

        welcome_title = ctk.CTkLabel(home_container, text=f"Willkommen im Prompt Archiv {self.version}", font=("Arial", 24, "bold"), text_color="#f59e0b")
        welcome_title.pack(pady=(0, 20))

        features = """Dein ultimatives Kommandozentrum für KI-Generierungen.

► GALERIE & ARCHIV
Organisiere deine KI-Bilder mit Prompts und Kategorien. Mit Massenverarbeitung, Metadaten-Erkennung und PDF-Export.

► PROMPT CREATOR
Ein dynamischer Baukasten für Winkel, Licht und Styles. Erstelle eigene Formeln und speichere sie dauerhaft.

► LORA TRAINING STUDIO
Bereite Bilder für das Training vor. Nutze die Großansicht zur Kontrolle und exportiere Alben als ZIP-Datei.

► TRESOR
Verschiebe private oder anstößige Bilder in einen passwortgeschützten Bereich.

► INTELLIGENTE WARTUNG
Das System-Modul bietet dir Fuzzy-Matching für Duplikate und ein speicherschonendes 1-Klick-ZIP-Backup.
"""
        desc_label = ctk.CTkLabel(home_container, text=features, font=("Arial", 14), justify="left", wraplength=800)
        desc_label.pack()

    # ==========================================
    # MODUL 1: GALERIE (Inkl. Massenverarbeitung)
    # ==========================================
    def setup_gallery_tab(self):
        self.galerie_layout = ctk.CTkFrame(self.tab_galerie, fg_color="transparent")
        self.galerie_layout.pack(fill="both", expand=True)

        self.sidebar_frame = ctk.CTkFrame(self.galerie_layout, width=220, corner_radius=0)
        self.sidebar_frame.pack(side="left", fill="y", padx=(0, 10), pady=0)

        ctk.CTkLabel(self.sidebar_frame, text="KATEGORIEN", font=("Arial", 14, "bold")).pack(pady=10)

        self.cat_list_frame = ctk.CTkScrollableFrame(self.sidebar_frame, fg_color="transparent")
        self.cat_list_frame.pack(fill="both", expand=True, padx=5, pady=5)

        self.btn_new_cat = ctk.CTkButton(self.sidebar_frame, text="+ Neue Kategorie", fg_color="#10b981", hover_color="#059669", command=self.add_category_dialog)
        self.btn_new_cat.pack(pady=10, padx=10, side="bottom")

        self.content_frame = ctk.CTkFrame(self.galerie_layout, fg_color="transparent")
        self.content_frame.pack(side="right", fill="both", expand=True)

        self.search_frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        self.search_frame.pack(fill="x", padx=10, pady=5)

        self.search_entry = ctk.CTkEntry(self.search_frame, placeholder_text="Suche...", width=300)
        self.search_entry.pack(side="left", padx=(0, 10))
        self.search_entry.bind("<Return>", lambda e: self.execute_search())

        self.search_btn = ctk.CTkButton(self.search_frame, text="Suchen", width=80, command=self.execute_search)
        self.search_btn.pack(side="left")

        # MASSENVERARBEITUNG LEISTE
        self.mass_action_frame = ctk.CTkFrame(self.content_frame, fg_color="#2a2a2b", height=40)
        self.mass_action_frame.pack(fill="x", padx=10, pady=(0, 5))

        self.mass_select_all_var = ctk.BooleanVar(value=False)
        self.chk_select_all = ctk.CTkCheckBox(self.mass_action_frame, text="Alle/Keine auswählen", variable=self.mass_select_all_var, command=self.toggle_select_all)
        self.chk_select_all.pack(side="left", padx=10, pady=10)

        self.btn_mass_del = ctk.CTkButton(self.mass_action_frame, text="🗑 Ausgewählte löschen", fg_color="#ef4444", hover_color="#b91c1c", width=150, command=self.mass_delete)
        self.btn_mass_del.pack(side="right", padx=10, pady=10)

        self.btn_mass_vault = ctk.CTkButton(self.mass_action_frame, text="🔒 In Tresor", width=110, fg_color="#7c3aed", hover_color="#6d28d9", command=self.mass_to_vault)
        self.btn_mass_vault.pack(side="right", padx=5, pady=10)

        self.btn_mass_move = ctk.CTkButton(self.mass_action_frame, text="In Kategorie verschieben ➔", width=180, fg_color="#3b82f6", command=self.mass_move)
        self.btn_mass_move.pack(side="right", padx=5, pady=10)

        self.mass_cat_var = ctk.StringVar(value="Nicht zugeordnet")
        self.mass_cat_drop = ctk.CTkOptionMenu(self.mass_action_frame, variable=self.mass_cat_var, values=["Nicht zugeordnet"], width=150)
        self.mass_cat_drop.pack(side="right", padx=5, pady=10)

        # GALERIE FRAME
        self.gallery_frame = ctk.CTkScrollableFrame(self.content_frame)
        self.gallery_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.pagination_frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        self.pagination_frame.pack(fill="x", pady=5)

        self.btn_prev = ctk.CTkButton(self.pagination_frame, text="< Vorherige", width=120, command=self.prev_page)
        self.btn_prev.pack(side="left", padx=10)

        self.lbl_page = ctk.CTkLabel(self.pagination_frame, text="Seite 1 von 1", font=("Arial", 14, "bold"))
        self.lbl_page.pack(side="left", expand=True)

        self.btn_next = ctk.CTkButton(self.pagination_frame, text="Nächste >", width=120, command=self.next_page)
        self.btn_next.pack(side="right", padx=10)

    # --- Massenverarbeitung Funktionen ---
    def toggle_select_all(self):
        is_selected = self.mass_select_all_var.get()
        for chk_var in self.selected_entries.values():
            chk_var.set(is_selected)

    def get_selected_ids(self):
        return [eid for eid, var in self.selected_entries.items() if var.get()]

    def mass_delete(self):
        ids_to_delete = self.get_selected_ids()
        if not ids_to_delete:
            messagebox.showwarning("Hinweis", "Du hast keine Bilder markiert!")
            return

        if messagebox.askyesno("Löschen", f"Möchtest du die {len(ids_to_delete)} ausgewählten Bilder wirklich löschen?"):
            self.delete_entries_with_files(ids_to_delete)
            self.load_gallery()

    def delete_entries_with_files(self, ids):
        """Löscht Einträge aus der Datenbank inkl. der zugehörigen Bilddateien."""
        with db_connection(self.db_path) as conn:
            c = conn.cursor()
            placeholders = ",".join(["?"] * len(ids))

            c.execute(f"SELECT image_path FROM entries WHERE id IN ({placeholders})", ids)
            for (img_path,) in c.fetchall():
                abs_path = resolve_path(self.data_path, img_path)
                if abs_path and os.path.exists(abs_path):
                    try:
                        os.remove(abs_path)
                    except OSError as e:
                        logging.warning("Datei konnte nicht gelöscht werden (%s): %s", abs_path, e)

            c.execute(f"DELETE FROM entries WHERE id IN ({placeholders})", ids)

    def mass_to_vault(self):
        ids_to_vault = self.get_selected_ids()
        if not ids_to_vault:
            messagebox.showwarning("Hinweis", "Du hast keine Bilder markiert!")
            return

        if not self.vault_has_password():
            messagebox.showinfo("Tresor", "Lege zuerst im Tab 'Tresor' ein Passwort fest.")
            self.tabview.set("Tresor")
            return

        with db_connection(self.db_path) as conn:
            placeholders = ",".join(["?"] * len(ids_to_vault))
            conn.cursor().execute(f"UPDATE entries SET is_vault=1 WHERE id IN ({placeholders})", ids_to_vault)

        self.load_gallery()
        messagebox.showinfo("Tresor", f"{len(ids_to_vault)} Bild(er) in den Tresor verschoben.")

    def mass_move(self):
        ids_to_move = self.get_selected_ids()
        if not ids_to_move:
            messagebox.showwarning("Hinweis", "Du hast keine Bilder markiert!")
            return

        target_cat = "" if self.mass_cat_var.get() == "Nicht zugeordnet" else self.mass_cat_var.get()

        with db_connection(self.db_path) as conn:
            c = conn.cursor()
            placeholders = ",".join(["?"] * len(ids_to_move))
            c.execute(f"UPDATE entries SET category=? WHERE id IN ({placeholders})", [target_cat] + ids_to_move)
        self.load_gallery()

    # --- Standard Galerie Funktionen ---
    def execute_search(self):
        self.current_page = 1
        self.load_gallery()

    def prev_page(self):
        if self.current_page > 1:
            self.current_page -= 1
            self.load_gallery()

    def next_page(self):
        if self.current_page < getattr(self, 'total_pages', 1):
            self.current_page += 1
            self.load_gallery()

    def add_category_dialog(self):
        dialog = ctk.CTkInputDialog(text="Name der Kategorie:", title="Kategorie")
        name = dialog.get_input()
        if name and name.strip():
            with db_connection(self.db_path) as conn:
                conn.cursor().execute("INSERT OR IGNORE INTO category_list (name) VALUES (?)", (name.strip(),))
            self.load_gallery()

    def edit_category(self, old_name):
        dialog = ctk.CTkInputDialog(text=f"Neuer Name für '{old_name}':", title="Bearbeiten")
        new_name = dialog.get_input()
        if new_name and new_name.strip() and new_name.strip() != old_name:
            clean_new = new_name.strip()
            try:
                with db_connection(self.db_path) as conn:
                    c = conn.cursor()
                    c.execute("UPDATE category_list SET name=? WHERE name=?", (clean_new, old_name))
                    c.execute("UPDATE entries SET category=? WHERE category=?", (clean_new, old_name))
            except sqlite3.IntegrityError:
                messagebox.showwarning("Hinweis", f"Die Kategorie '{clean_new}' existiert bereits.")
                return

            if self.current_category_filter == old_name:
                self.current_category_filter = clean_new
            self.load_gallery()

    def update_sidebar(self):
        for widget in self.cat_list_frame.winfo_children():
            widget.destroy()

        self.add_sidebar_button("Alle Prompts", None, False)
        self.add_sidebar_button("Nicht zugeordnet", "", False)

        with db_connection(self.db_path) as conn:
            cats = conn.cursor().execute("SELECT name FROM category_list ORDER BY name ASC").fetchall()

        for cat in cats:
            self.add_sidebar_button(cat[0], cat[0], True)

        self.update_add_tab_dropdown([c[0] for c in cats])

        cat_list = ["Nicht zugeordnet"] + [c[0] for c in cats]
        self.mass_cat_drop.configure(values=cat_list)
        if self.mass_cat_var.get() not in cat_list:
            self.mass_cat_var.set("Nicht zugeordnet")

    def add_sidebar_button(self, text, val, is_custom):
        active = (self.current_category_filter == val)
        frame = ctk.CTkFrame(self.cat_list_frame, fg_color="transparent")
        frame.pack(fill="x", pady=2)

        btn_color = "#3b82f6" if active else "transparent"
        btn = ctk.CTkButton(frame, text=text, fg_color=btn_color, anchor="w", command=lambda v=val: self.set_filter(v))
        btn.pack(side="left", fill="x", expand=True)

        if is_custom:
            edit_btn = ctk.CTkButton(frame, text="✏️", width=30, fg_color="transparent", command=lambda t=text: self.edit_category(t))
            edit_btn.pack(side="right", padx=(2, 0))

    def set_filter(self, val):
        self.current_category_filter = val
        self.current_page = 1
        self.load_gallery()

    def load_gallery(self):
        self.update_sidebar()

        self.selected_entries = {}
        self.mass_select_all_var.set(False)

        for widget in self.gallery_frame.winfo_children():
            widget.destroy()

        if not os.path.exists(self.db_path):
            return

        columns = 4
        self.gallery_frame.grid_columnconfigure(0, weight=1)
        self.gallery_frame.grid_columnconfigure(columns + 1, weight=1)

        search = self.search_entry.get().strip()
        params = []
        conds = []

        if self.current_category_filter == "":
            conds.append("(category IS NULL OR category = '')")
        elif self.current_category_filter:
            conds.append("category = ?")
            params.append(self.current_category_filter)

        if search:
            conds.append("(prompt LIKE ? OR notes LIKE ? OR category LIKE ?)")
            search_str = f"%{search}%"
            params.extend([search_str, search_str, search_str])

        # Tresor-Einträge nie in der normalen Galerie anzeigen
        conds.append("(is_vault IS NULL OR is_vault = 0)")

        where_clause = " WHERE " + " AND ".join(conds)

        with db_connection(self.db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM entries" + where_clause, params)
            total = c.fetchone()[0]

            self.total_pages = math.ceil(total / self.items_per_page) if total > 0 else 1
            if self.current_page > self.total_pages:
                self.current_page = self.total_pages
            self.lbl_page.configure(text=f"Seite {self.current_page} von {self.total_pages} ({total} Bilder)")

            offset = (self.current_page - 1) * self.items_per_page

            c.execute(
                f"SELECT id, prompt, image_path FROM entries {where_clause} "
                f"ORDER BY CAST(id AS INTEGER) DESC, id DESC LIMIT ? OFFSET ?",
                params + [self.items_per_page, offset]
            )
            entries = c.fetchall()

        for i, (eid, prompt_text, img_path) in enumerate(entries):
            row = i // columns
            col = (i % columns) + 1

            card = ctk.CTkFrame(self.gallery_frame, width=200, height=265, corner_radius=10)
            card.grid(row=row, column=col, padx=15, pady=15, sticky="n")
            card.grid_propagate(False)

            top_row = ctk.CTkFrame(card, fg_color="transparent", height=24)
            top_row.pack(fill="x", padx=5, pady=(5, 0))
            top_row.pack_propagate(False)

            chk_var = ctk.BooleanVar(value=False)
            self.selected_entries[eid] = chk_var

            chk = ctk.CTkCheckBox(top_row, text="", variable=chk_var, width=24, height=24)
            chk.pack(side="left")

            lbl_id = ctk.CTkLabel(top_row, text=f"#{total-offset-i}", font=("Arial", 11, "bold"), text_color="#a0a0a0")
            lbl_id.pack(side="right")

            abs_img_path = resolve_path(self.data_path, img_path)
            if abs_img_path and os.path.exists(abs_img_path):
                try:
                    img = load_thumbnail(abs_img_path, max_size=(360, 360), display_size=(180, 180))
                    img_btn = ctk.CTkButton(card, image=img, text="", fg_color="transparent", width=180, height=180, command=lambda e=eid: self.open_detail_view(e))
                    img_btn.pack(pady=(5, 0))
                except Exception as e:
                    logging.warning("Galerie-Bild konnte nicht geladen werden (%s): %s", abs_img_path, e)

            safe_p = str(prompt_text or "")
            short_p = (safe_p.replace("\n", " ")[:20] + "..") if len(safe_p) > 20 else safe_p

            lbl = ctk.CTkLabel(card, text=short_p, font=("Arial", 11), text_color="gray")
            lbl.pack(pady=5)

        # Offenen Tresor mit aktualisieren (z. B. nach Speichern/Löschen im Detailfenster)
        if self.vault_unlocked:
            self.load_vault()

    def open_detail_view(self, entry_id):
        DetailWindow(self, entry_id, self.db_path, self.data_path)

    # ==========================================
    # MODUL 2: NEUER EINTRAG (inkl. PNG-Metadaten)
    # ==========================================
    def setup_add_tab(self):
        self.new_img_path = None

        self.add_f = ctk.CTkFrame(self.tab_neu)
        self.add_f.pack(pady=20, padx=60, fill="both", expand=True)

        self.btn_select = ctk.CTkButton(self.add_f, text="Bild auswählen", command=self.select_image)
        self.btn_select.pack(pady=10)

        self.add_img_lbl = ctk.CTkLabel(self.add_f, text="Kein Bild")
        self.add_img_lbl.pack(pady=10)

        self.lbl_meta_status = ctk.CTkLabel(self.add_f, text="", font=("Arial", 11), text_color="#10b981")
        self.lbl_meta_status.pack(pady=(0, 5))

        self.cat_var_add = ctk.StringVar(value="Nicht zugeordnet")
        self.cat_drop_add = ctk.CTkOptionMenu(self.add_f, variable=self.cat_var_add, values=["Nicht zugeordnet"], width=400)
        self.cat_drop_add.pack(pady=5)

        self.p_ent = ctk.CTkTextbox(self.add_f, height=150, font=("Consolas", 13), fg_color="#1e1e1f", text_color="#d4d4d8")
        self.p_ent.pack(fill="x", padx=40, pady=(5, 0))

        self.lbl_char_add = ctk.CTkLabel(self.add_f, text="Zeichen: 0", font=("Arial", 11, "bold"), text_color="#a0a0a0")
        self.lbl_char_add.pack(anchor="e", padx=40, pady=(0, 5))
        self.p_ent.bind("<KeyRelease>", self.update_char_count_add)

        self.n_ent = ctk.CTkTextbox(self.add_f, height=60)
        self.n_ent.pack(fill="x", padx=40, pady=5)

        self.save_btn = ctk.CTkButton(self.add_f, text="Speichern", fg_color="#10b981", command=self.save_new)
        self.save_btn.pack(pady=20)

    def update_char_count_add(self, event=None):
        count = len(self.p_ent.get("0.0", "end-1c"))
        self.lbl_char_add.configure(text=f"Zeichen: {count}")

    def update_add_tab_dropdown(self, cats):
        vals = ["Nicht zugeordnet"] + cats
        self.cat_drop_add.configure(values=vals)
        if self.cat_var_add.get() not in vals:
            self.cat_var_add.set("Nicht zugeordnet")

    def select_image(self):
        path = filedialog.askopenfilename(filetypes=[("Bilder", "*.png *.jpg *.webp *.jpeg")])
        if path:
            self.new_img_path = path
            try:
                img = load_thumbnail(path, max_size=(300, 300), display_size=(150, 150))
                self.add_img_lbl.configure(image=img, text="")
            except Exception as e:
                logging.warning("Vorschaubild konnte nicht geladen werden (%s): %s", path, e)
                messagebox.showerror("Fehler", f"Bild konnte nicht geöffnet werden:\n{e}")
                self.new_img_path = None
                return

            # Metadaten automatisch auslesen (Fooocus, A1111, ComfyUI)
            meta_prompt, meta_notes = extract_prompt_from_image(path)
            if meta_prompt:
                current_p = self.p_ent.get("0.0", "end-1c").strip()
                if not current_p:
                    self.p_ent.insert("0.0", meta_prompt)
                    self.update_char_count_add()
                    self.lbl_meta_status.configure(text="✔ Prompt automatisch aus Bild-Metadaten übernommen")
                else:
                    self.lbl_meta_status.configure(text="ℹ Bild enthält Metadaten (Prompt-Feld war bereits ausgefüllt)")

                if meta_notes and not self.n_ent.get("0.0", "end-1c").strip():
                    self.n_ent.insert("0.0", meta_notes)
            else:
                self.lbl_meta_status.configure(text="")

    def save_new(self):
        if not self.new_img_path:
            messagebox.showwarning("Hinweis", "Bitte wähle zuerst ein Bild aus.")
            return

        eid = f"{int(datetime.now().timestamp())}_{uuid.uuid4().hex[:6]}"
        cat = "" if self.cat_var_add.get() == "Nicht zugeordnet" else self.cat_var_add.get()
        p = self.p_ent.get("0.0", "end-1c").strip()
        n = self.n_ent.get("0.0", "end-1c").strip()

        ext = os.path.splitext(self.new_img_path)[1].lower() or ".png"
        filename = f"bild_{eid}{ext}"
        target_abs = os.path.join(self.export_folder, filename)
        rel_path = os.path.join("Archiv_Bilder", filename)
        shutil.copy(self.new_img_path, target_abs)

        with db_connection(self.db_path) as conn:
            conn.cursor().execute(
                "INSERT INTO entries (id, prompt, notes, date, image_path, category) VALUES (?,?,?,?,?,?)",
                (eid, p, n, datetime.now().strftime("%d.%m.%Y, %H:%M"), rel_path, cat)
            )

        self.new_img_path = None
        self.add_img_lbl.configure(image=None, text="Kein Bild gewählt")
        self.lbl_meta_status.configure(text="")
        self.p_ent.delete("0.0", "end")
        self.n_ent.delete("0.0", "end")
        self.update_char_count_add()

        self.load_gallery()
        self.tabview.set("Galerie")

    # ==========================================
    # MODUL 3: PROMPT CREATOR
    # ==========================================
    def setup_creator_tab(self):
        self.default_opts = {
            'dir': ['Auto', 'Front View (Vorderansicht)', '30 Degree View (Leicht schräg / 30 Grad)', 'Three-Quarter View (Halbprofil / 45 Grad)', 'Profile View (Seitenansicht)', 'Back View (Rückansicht)', 'High Angle View (Vogelperspektive)', 'Low Angle View (Froschperspektive)', 'Overhead View (Draufsicht)', 'extreme low angle shot from between feet looking up (Zwischen den Beinen nach oben)'],
            'shot': ['Auto', 'Close Up (Nahaufnahme)', 'Upper Body (Oberkörper)', 'Full Body (Ganzkörper)', 'Full body, entire character in frame (Ganzkörper komplett im Bild)', 'Wide Shot (Weitwinkel)'],
            'pose': ['Auto', 'Standing (Stehend)', 'Sitting (Sitzend)', 'Walking (Gehend)', 'Running (Rennend)', 'Jumping (Springend)', 'Laying Down (Liegend)', 'Lying on Stomach (Auf dem Bauch)', 'Lying on Back (Auf dem Rücken)', 'Crouching (Hockend)', 'Kneeling (Kniend)', 'Making Heart with Hands (Herz-Geste)'],
            'outfit': ['Auto', 'Casual streetwear (Legere Kleidung)', 'Elegant evening attire (Abendgarderobe)', 'Futuristic cyber armor (Cyber-Rüstung)', 'Medieval knight armor (Ritterrüstung)', 'Bohemian festival wear (Boho-Festival)', 'Sharp business suit (Geschäftsanzug)', 'Sci-fi space suit (Raumanzug)', 'Sexy outfit (Sexy outfit)', 'Erotic outfit (Erotisches Outfit)'],
            'acc': ['Auto', 'Stylish sunglasses (Sonnenbrille)', 'Vintage pocket watch (Taschenuhr)', 'Glowing magical staff (Zauberstab)', 'Futuristic cyber goggles (Cyber-Brille)', 'Elegant pearl necklace (Perlenkette)', 'Leather backpack (Lederrucksack)', 'Katana sword (Katana-Schwert)'],
            'light': ['Auto', 'Cinematic Lighting (Filmisch)', 'Studio Lighting (Studio)', 'Natural Light (Natürlich)', 'Golden Hour (Goldene Stunde)', 'Volumetric Lighting (Volumetrisch)', 'Neon Lights (Neon)', 'Moody Dark Lighting (Düster)'],
            'fx': ['Auto', 'Fine golden glitter particles spiraling upwards (Goldene Glitzerpartikel)', 'Floating glowing embers (Glühende Funken)', 'Magical glowing aura (Magische Aura)', 'Holographic glitch effect (Glitch-Effekt)', 'Rain and dramatic splashes (Regen)', 'Ethereal smoke swirling (Rauch)'],
            'vibe': ['Auto', 'Sexy (Sexy)', 'Purely erotic (Rein erotisch)', 'Cute and innocent (Süß/Unschuldig)', 'Dark and mysterious (Mysteriös)', 'Fierce and powerful (Wild/Kraftvoll)'],
            'bg': ['Auto', 'Cyberpunk city street (Cyberpunk-Straße)', 'Lush enchanted forest (Zauberwald)', 'Minimalist white studio (Weißes Studio)', 'Abandoned sci-fi facility (Sci-Fi-Anlage)', 'Cozy sunlit cafe (Café)', 'Deep space nebula (Tiefenraum-Nebel)', 'Neon-lit Tokyo alley (Tokio-Gasse)', 'Apocalyptic wasteland (Ödland)', 'Snowy landscape (Im Schnee)', 'Tropical beach with palm trees (Strand/Palmen)', 'Deep lush jungle (Dschungel)'],
            'ratio': ['Auto', '1:1', '16:9', '9:16', '4:3', '3:4', '21:9']
        }
        self.creator_container = ctk.CTkFrame(self.tab_creator, fg_color="transparent")
        self.creator_container.pack(fill="both", expand=True)
        self.reload_creator_ui(first_load=True)

    def reload_creator_ui(self, first_load=False):
        if not first_load:
            saved_state = {
                'dir': self.hist_dir.copy(),
                'shot': self.hist_shot.copy(),
                'pose': self.hist_pose.copy(),
                'outfit': self.hist_outfit.copy(),
                'acc': self.hist_acc.copy(),
                'light': self.hist_light.copy(),
                'fx': self.hist_fx.copy(),
                'vibe': self.hist_vibe.copy(),
                'bg': self.hist_bg.copy(),
                'ratio': self.hist_ratio.copy(),
                'custom': self.custom_entry.get()
            }
        else:
            saved_state = None

        for widget in self.creator_container.winfo_children():
            widget.destroy()

        with db_connection(self.db_path) as conn:
            custom_rows = conn.cursor().execute("SELECT category, option_text FROM custom_creator_opts").fetchall()

        customs = {k: [] for k in self.default_opts.keys()}
        for cat, opt in custom_rows:
            if cat in customs and opt not in customs[cat] and opt not in self.default_opts[cat]:
                customs[cat].append(opt)

        def make_vars(cat):
            opts = self.default_opts[cat] + customs[cat]
            return {o: ctk.BooleanVar(value=(o == 'Auto')) for o in opts}, ['Auto'], opts

        self.dict_dir, self.hist_dir, self.opts_dir = make_vars('dir')
        self.dict_shot, self.hist_shot, self.opts_shot = make_vars('shot')
        self.dict_pose, self.hist_pose, self.opts_pose = make_vars('pose')
        self.dict_outfit, self.hist_outfit, self.opts_outfit = make_vars('outfit')
        self.dict_acc, self.hist_acc, self.opts_acc = make_vars('acc')
        self.dict_light, self.hist_light, self.opts_light = make_vars('light')
        self.dict_fx, self.hist_fx, self.opts_fx = make_vars('fx')
        self.dict_vibe, self.hist_vibe, self.opts_vibe = make_vars('vibe')
        self.dict_bg, self.hist_bg, self.opts_bg = make_vars('bg')
        self.dict_ratio, self.hist_ratio, self.opts_ratio = make_vars('ratio')

        tabs = ctk.CTkTabview(self.creator_container)
        tabs.pack(fill="both", expand=True, padx=20, pady=(10, 0))

        t_cam = tabs.add("1. Kamera")
        t_pose = tabs.add("2. Posen")
        t_outfit = tabs.add("3. Outfit")
        t_light = tabs.add("4. Licht")
        t_fx = tabs.add("5. Effekte")
        t_vibe = tabs.add("6. Stimmung")
        t_bg = tabs.add("7. Hintergrund")
        t_ratio = tabs.add("8. Format")

        self._build_multi_group(t_cam, "Richtung", self.opts_dir, self.dict_dir, self.hist_dir, 'dir')
        self._build_multi_group(t_cam, "Größe", self.opts_shot, self.dict_shot, self.hist_shot, 'shot')
        self._build_multi_group(t_pose, "Pose", self.opts_pose, self.dict_pose, self.hist_pose, 'pose')
        self._build_multi_group(t_outfit, "Outfit", self.opts_outfit, self.dict_outfit, self.hist_outfit, 'outfit')
        self._build_multi_group(t_outfit, "Accessoire", self.opts_acc, self.dict_acc, self.hist_acc, 'acc')
        self._build_multi_group(t_light, "Licht", self.opts_light, self.dict_light, self.hist_light, 'light')
        self._build_multi_group(t_fx, "Effekte", self.opts_fx, self.dict_fx, self.hist_fx, 'fx')
        self._build_multi_group(t_vibe, "Vibe", self.opts_vibe, self.dict_vibe, self.hist_vibe, 'vibe')
        self._build_multi_group(t_bg, "Hintergrund", self.opts_bg, self.dict_bg, self.hist_bg, 'bg')
        self._build_multi_group(t_ratio, "Format", self.opts_ratio, self.dict_ratio, self.hist_ratio, 'ratio')

        prev_f = ctk.CTkFrame(self.creator_container, fg_color="#2a2a2b", border_width=1, border_color="#eab308")
        prev_f.pack(fill="x", padx=20, pady=20)

        ctk.CTkLabel(prev_f, text="EIGENE ZUSÄTZE", font=("Arial", 11, "bold"), text_color="#a0a0a0").pack(anchor="w", padx=10, pady=(10, 0))
        self.custom_entry = ctk.CTkEntry(prev_f, placeholder_text="z.B. masterpiece, highly detailed...", font=("Consolas", 13), fg_color="#1e1e1f")
        self.custom_entry.pack(fill="x", padx=10, pady=5)
        self.custom_entry.bind("<KeyRelease>", self.update_creator_prompt)

        ctk.CTkLabel(prev_f, text="GENERIERTER PROMPT", font=("Arial", 11, "bold"), text_color="#a0a0a0").pack(anchor="w", padx=10, pady=(10, 0))
        self.creator_preview = ctk.CTkTextbox(prev_f, height=80, font=("Consolas", 14), text_color="white", fg_color="transparent")
        self.creator_preview.pack(fill="x", padx=10, pady=5)
        self.creator_preview.insert("0.0", "Wähle Optionen...")

        btn_f = ctk.CTkFrame(prev_f, fg_color="transparent")
        btn_f.pack(fill="x", padx=10, pady=(0, 10))

        ctk.CTkButton(btn_f, text="↻ Reset", fg_color="#ef4444", width=80, command=self.reset_creator).pack(side="right", padx=(10, 0))
        self.btn_copy_creator = ctk.CTkButton(btn_f, text="Kopieren", fg_color="#eab308", text_color="black", font=("Arial", 14, "bold"), command=self.copy_creator_prompt)
        self.btn_copy_creator.pack(side="right")
        ctk.CTkButton(btn_f, text="Übernehmen", fg_color="#3b82f6", command=self.send_creator_to_add_tab).pack(side="left")

        if not first_load and saved_state:
            def restore(hist, dict_obj, saved_list):
                for k in dict_obj:
                    dict_obj[k].set(False)
                hist.clear()
                for item in saved_list:
                    if item in dict_obj:
                        hist.append(item)
                        dict_obj[item].set(True)
                if not hist:
                    hist.append('Auto')
                    dict_obj['Auto'].set(True)

            restore(self.hist_dir, self.dict_dir, saved_state['dir'])
            restore(self.hist_shot, self.dict_shot, saved_state['shot'])
            restore(self.hist_pose, self.dict_pose, saved_state['pose'])
            restore(self.hist_outfit, self.dict_outfit, saved_state['outfit'])
            restore(self.hist_acc, self.dict_acc, saved_state['acc'])
            restore(self.hist_light, self.dict_light, saved_state['light'])
            restore(self.hist_fx, self.dict_fx, saved_state['fx'])
            restore(self.hist_vibe, self.dict_vibe, saved_state['vibe'])
            restore(self.hist_bg, self.dict_bg, saved_state['bg'])
            restore(self.hist_ratio, self.dict_ratio, saved_state['ratio'])

            self.custom_entry.insert(0, saved_state['custom'])

        self.update_creator_prompt()

    def add_custom_creator_option(self, cat):
        d = ctk.CTkInputDialog(text="Neuer Eintrag:", title="Option hinzufügen")
        val = d.get_input()
        if val and val.strip():
            clean_val = val.strip()
            if clean_val in self.default_opts.get(cat, []):
                messagebox.showinfo("Hinweis", "Diese Option existiert bereits in den Standardwerten.")
                return
            with db_connection(self.db_path) as conn:
                c = conn.cursor()
                exists = c.execute(
                    "SELECT 1 FROM custom_creator_opts WHERE category=? AND option_text=?",
                    (cat, clean_val)
                ).fetchone()
                if exists:
                    messagebox.showinfo("Hinweis", "Diese eigene Option existiert bereits.")
                    return
                c.execute("INSERT INTO custom_creator_opts (category, option_text) VALUES (?, ?)", (cat, clean_val))
            self.reload_creator_ui()

    def del_custom_creator_option(self, cat, opt):
        if messagebox.askyesno("Löschen", f"'{opt}' entfernen?"):
            with db_connection(self.db_path) as conn:
                conn.cursor().execute("DELETE FROM custom_creator_opts WHERE category=? AND option_text=?", (cat, opt))
            self.reload_creator_ui()

    def _build_multi_group(self, parent, title, opts, d_obj, h_obj, cat_id):
        f = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=10, pady=5)

        h = ctk.CTkFrame(f, fg_color="transparent")
        h.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(h, text=title, font=("Arial", 14, "bold"), text_color="#eab308").pack(side="left")
        ctk.CTkButton(h, text="+ Neu", width=50, height=24, fg_color="#10b981", command=lambda c=cat_id: self.add_custom_creator_option(c)).pack(side="right")

        for o in opts:
            r = ctk.CTkFrame(f, fg_color="transparent")
            r.pack(fill="x", pady=2)

            cb = ctk.CTkCheckBox(r, text=o, variable=d_obj[o], command=lambda v=o, db=d_obj, hb=h_obj: self._handle_multi_click(v, db, hb))
            cb.pack(side="left")

            if o not in self.default_opts[cat_id]:
                btn_del = ctk.CTkButton(r, text="🗑", width=24, height=24, fg_color="transparent", text_color="#ef4444", command=lambda c=cat_id, v=o: self.del_custom_creator_option(c, v))
                btn_del.pack(side="right")

    def _handle_multi_click(self, option, dict_obj, history_list):
        if option == 'Auto':
            history_list.clear()
            history_list.append('Auto')
            for k in dict_obj:
                dict_obj[k].set(k == 'Auto')
        else:
            if 'Auto' in history_list:
                history_list.remove('Auto')
                dict_obj['Auto'].set(False)

            if option in history_list:
                history_list.remove(option)
                dict_obj[option].set(False)
                if not history_list:
                    history_list.append('Auto')
                    dict_obj['Auto'].set(True)
            else:
                if len(history_list) < 2:
                    history_list.append(option)
                    dict_obj[option].set(True)
                else:
                    oldest = history_list.pop(0)
                    dict_obj[oldest].set(False)
                    history_list.append(option)
                    dict_obj[option].set(True)

        self.update_creator_prompt()

    def update_creator_prompt(self, *args):
        trans_map = {
            'Vorderansicht': 'Front View', 'Leicht schräg / 30 Grad': '30 Degree View', 'Halbprofil / 45 Grad': 'Three-Quarter View',
            'Seitenansicht': 'Profile View', 'Rückansicht': 'Back View', 'Vogelperspektive': 'High Angle View',
            'Froschperspektive': 'Low Angle View', 'Draufsicht': 'Overhead View', 'Zwischen den Beinen nach oben': 'extreme low angle shot from between feet looking up',
            'Nahaufnahme': 'Close Up', 'Oberkörper': 'Upper Body', 'Ganzkörper': 'Full Body', 'Ganzkörper komplett im Bild': 'Full body, entire character in frame', 'Weitwinkel': 'Wide Shot'
        }

        def clean(s):
            match = re.match(r'^(.*?)\s*\(.*?\)$', s)
            german = match.group(1).strip() if match else s
            return trans_map.get(german, re.sub(r'\s*\(.*?\)', '', s))

        parts = []

        def add_part(prefix, hist, joiner=" and "):
            if 'Auto' not in hist and hist:
                parts.append(f"{prefix}: {joiner.join([clean(i) for i in hist])}")

        add_part("Camera Angle", self.hist_dir)
        add_part("Camera Shot", self.hist_shot)
        add_part("Pose", self.hist_pose)
        add_part("Outfit", self.hist_outfit, " mixed with ")
        add_part("Accessory", self.hist_acc)
        add_part("Lighting", self.hist_light)
        add_part("Effects", self.hist_fx)
        add_part("Vibe", self.hist_vibe)
        add_part("Background", self.hist_bg, " mixed with ")
        add_part("Aspect Ratio", self.hist_ratio, " ")

        final_prompt = ", ".join(parts)
        custom_txt = self.custom_entry.get().strip()

        if custom_txt:
            if final_prompt:
                final_prompt = f"{final_prompt}, {custom_txt}"
            else:
                final_prompt = custom_txt

        self.creator_preview.delete("0.0", "end")
        self.creator_preview.insert("0.0", final_prompt if final_prompt else "Wähle Optionen...")
        self.btn_copy_creator.configure(state="normal" if final_prompt else "disabled")

    def reset_creator(self):
        all_dicts = [self.dict_dir, self.dict_shot, self.dict_pose, self.dict_outfit, self.dict_acc, self.dict_light, self.dict_fx, self.dict_vibe, self.dict_bg, self.dict_ratio]
        all_hists = [self.hist_dir, self.hist_shot, self.hist_pose, self.hist_outfit, self.hist_acc, self.hist_light, self.hist_fx, self.hist_vibe, self.hist_bg, self.hist_ratio]

        for d in all_dicts:
            for k in d:
                d[k].set(k == 'Auto')

        for h in all_hists:
            h.clear()
            h.append('Auto')

        self.custom_entry.delete(0, 'end')
        self.update_creator_prompt()

    def copy_creator_prompt(self):
        txt = self.creator_preview.get("0.0", "end").strip()
        if txt and txt != "Wähle Optionen...":
            self.clipboard_clear()
            self.clipboard_append(txt)
            self.btn_copy_creator.configure(text="✔ Kopiert!", fg_color="#10b981")
            self.after(2000, lambda: self.btn_copy_creator.configure(text="Kopieren", fg_color="#eab308"))

    def send_creator_to_add_tab(self):
        txt = self.creator_preview.get("0.0", "end-1c").strip()
        if txt and txt != "Wähle Optionen...":
            self.p_ent.delete("0.0", "end")
            self.p_ent.insert("0.0", txt)
            self.update_char_count_add()
            self.tabview.set("Neuer Eintrag")

    # ==========================================
    # MODUL 4: LORA TRAINING
    # ==========================================
    def setup_lora_tab(self):
        layout = ctk.CTkFrame(self.tab_lora, fg_color="transparent")
        layout.pack(fill="both", expand=True)

        sidebar = ctk.CTkFrame(layout, width=250, corner_radius=0)
        sidebar.pack(side="left", fill="y", padx=(0, 10), pady=0)

        ctk.CTkLabel(sidebar, text="FOTOALBEN", font=("Arial", 14, "bold")).pack(pady=10)

        self.lora_album_list_frame = ctk.CTkScrollableFrame(sidebar, fg_color="transparent")
        self.lora_album_list_frame.pack(fill="both", expand=True, padx=5, pady=5)

        ctk.CTkButton(sidebar, text="+ Neues Album", fg_color="#8b5cf6", command=self.create_lora_album).pack(pady=10, padx=10, side="bottom")

        content = ctk.CTkFrame(layout, fg_color="transparent")
        content.pack(side="right", fill="both", expand=True)

        topbar = ctk.CTkFrame(content, fg_color="#2a2a2b", height=60)
        topbar.pack(fill="x", padx=10, pady=(0, 10))

        self.lbl_lora_title = ctk.CTkLabel(topbar, text="Kein Album", font=("Arial", 18, "bold"))
        self.lbl_lora_title.pack(side="left", padx=20, pady=15)

        self.lbl_lora_count = ctk.CTkLabel(topbar, text="0 Bilder", text_color="#a0a0a0")
        self.lbl_lora_count.pack(side="left", padx=20)

        self.btn_export_lora = ctk.CTkButton(topbar, text="ZIP Export", fg_color="#10b981", state="disabled", command=self.export_lora_album)
        self.btn_export_lora.pack(side="right", padx=10)

        self.btn_add_lora_imgs = ctk.CTkButton(topbar, text="+ Bilder", state="disabled", command=self.add_lora_images)
        self.btn_add_lora_imgs.pack(side="right", padx=10)

        self.lora_gallery_frame = ctk.CTkScrollableFrame(content)
        self.lora_gallery_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.refresh_lora_sidebar()

    def create_lora_album(self):
        d = ctk.CTkInputDialog(text="Albumname:", title="Erstellen")
        name = d.get_input()
        if name and name.strip():
            aid = f"album_{int(datetime.now().timestamp())}_{uuid.uuid4().hex[:4]}"
            os.makedirs(os.path.join(self.lora_folder, aid), exist_ok=True)

            with db_connection(self.db_path) as conn:
                conn.cursor().execute("INSERT INTO lora_albums (id, name) VALUES (?, ?)", (aid, name.strip()))

            self.refresh_lora_sidebar()
            self.open_lora_album(aid, name.strip())

    def refresh_lora_sidebar(self):
        for w in self.lora_album_list_frame.winfo_children():
            w.destroy()

        with db_connection(self.db_path) as conn:
            albs = conn.cursor().execute("SELECT id, name FROM lora_albums ORDER BY name ASC").fetchall()

        for aid, a_name in albs:
            f = ctk.CTkFrame(self.lora_album_list_frame, fg_color="#3b82f6" if self.current_lora_album_id == aid else "transparent")
            f.pack(fill="x", pady=2)

            btn = ctk.CTkButton(f, text=a_name, fg_color="transparent", anchor="w", command=lambda i=aid, n=a_name: self.open_lora_album(i, n))
            btn.pack(side="left", fill="x", expand=True)

            btn_del = ctk.CTkButton(f, text="🗑", width=30, fg_color="transparent", text_color="#ef4444", command=lambda i=aid, n=a_name: self.delete_lora_album(i, n))
            btn_del.pack(side="right")

    def open_lora_album(self, aid, a_name):
        self.current_lora_album_id = aid
        self.refresh_lora_sidebar()
        self.lbl_lora_title.configure(text=a_name)
        self.btn_add_lora_imgs.configure(state="normal")
        self.btn_export_lora.configure(state="normal")
        self.refresh_lora_gallery()

    def refresh_lora_gallery(self):
        for w in self.lora_gallery_frame.winfo_children():
            w.destroy()

        if not self.current_lora_album_id:
            return

        with db_connection(self.db_path) as conn:
            imgs = conn.cursor().execute(
                "SELECT id, image_path FROM lora_images WHERE album_id = ?",
                (self.current_lora_album_id,)
            ).fetchall()

        self.lbl_lora_count.configure(text=f"{len(imgs)} Bilder")
        cols = 5

        for i, (iid, ip) in enumerate(imgs):
            row = i // cols
            col = (i % cols) + 1

            card = ctk.CTkFrame(self.lora_gallery_frame, width=160, height=200, corner_radius=10)
            card.grid(row=row, column=col, padx=10, pady=10, sticky="n")
            card.grid_propagate(False)

            abs_ip = resolve_path(self.data_path, ip)
            if abs_ip and os.path.exists(abs_ip):
                try:
                    ctk_img = load_thumbnail(abs_ip, max_size=(280, 280), display_size=(140, 140))
                    btn_img = ctk.CTkButton(card, image=ctk_img, text="", fg_color="transparent", width=140, height=140, command=lambda p=abs_ip: ImagePreviewWindow(self, p))
                    btn_img.pack(pady=(10, 5))
                except Exception as e:
                    logging.warning("LoRA-Bild konnte nicht geladen werden (%s): %s", abs_ip, e)

            btn_del = ctk.CTkButton(card, text="Entfernen", width=120, height=24, fg_color="#ef4444", command=lambda i=iid, p=abs_ip: self.remove_lora_image(i, p))
            btn_del.pack(pady=5)

    def add_lora_images(self):
        if not self.current_lora_album_id:
            return
        fps = filedialog.askopenfilenames(filetypes=[("Bilder", "*.png *.jpg *.webp *.jpeg")])
        if fps:
            album_dir = os.path.join(self.lora_folder, self.current_lora_album_id)
            os.makedirs(album_dir, exist_ok=True)

            with db_connection(self.db_path) as conn:
                c = conn.cursor()
                base_ts = int(datetime.now().timestamp() * 1000)
                for idx, fp in enumerate(fps):
                    iid = f"limg_{base_ts}_{idx}_{uuid.uuid4().hex[:4]}"
                    ext = os.path.splitext(fp)[1].lower() or ".png"
                    filename = f"{iid}{ext}"
                    target_abs = os.path.join(album_dir, filename)
                    rel_path = os.path.join("LoRA_Alben", self.current_lora_album_id, filename)
                    shutil.copy(fp, target_abs)
                    c.execute(
                        "INSERT INTO lora_images (id, album_id, image_path) VALUES (?, ?, ?)",
                        (iid, self.current_lora_album_id, rel_path)
                    )
            self.refresh_lora_gallery()

    def remove_lora_image(self, iid, abs_ip):
        if not messagebox.askyesno("Entfernen", "Dieses Bild wirklich aus dem Album löschen?"):
            return
        with db_connection(self.db_path) as conn:
            conn.cursor().execute("DELETE FROM lora_images WHERE id=?", (iid,))

        if abs_ip and os.path.exists(abs_ip):
            try:
                os.remove(abs_ip)
            except OSError as e:
                logging.warning("LoRA-Datei konnte nicht gelöscht werden (%s): %s", abs_ip, e)
        self.refresh_lora_gallery()

    def delete_lora_album(self, aid, a_name):
        if messagebox.askyesno("Löschen", f"Album '{a_name}' wirklich löschen?"):
            with db_connection(self.db_path) as conn:
                conn.cursor().execute("DELETE FROM lora_albums WHERE id=?", (aid,))
                conn.cursor().execute("DELETE FROM lora_images WHERE album_id=?", (aid,))

            af = os.path.join(self.lora_folder, aid)
            if os.path.exists(af):
                shutil.rmtree(af, ignore_errors=True)

            if self.current_lora_album_id == aid:
                self.current_lora_album_id = None
                self.lbl_lora_title.configure(text="Kein Album")
                self.lbl_lora_count.configure(text="0 Bilder")
                self.btn_add_lora_imgs.configure(state="disabled")
                self.btn_export_lora.configure(state="disabled")
                for w in self.lora_gallery_frame.winfo_children():
                    w.destroy()

            self.refresh_lora_sidebar()

    def export_lora_album(self):
        af = os.path.join(self.lora_folder, self.current_lora_album_id)
        if not os.path.exists(af) or not os.listdir(af):
            messagebox.showwarning("Leer", "Das Album ist leer!")
            return

        sp = filedialog.asksaveasfilename(defaultextension=".zip", initialfile=f"LoRA_{self.lbl_lora_title.cget('text')}.zip")
        if sp:
            shutil.make_archive(os.path.splitext(sp)[0], 'zip', af)
            messagebox.showinfo("Erfolg", "ZIP erfolgreich erstellt!")

    # ==========================================
    # MODUL 6: TRESOR (passwortgeschützter Bereich)
    # ==========================================
    # Hinweis: Die Bilder werden nur im Programm versteckt, nicht verschlüsselt.
    # Das Passwort wird nie im Klartext gespeichert, sondern als gesalzener PBKDF2-Hash.

    @staticmethod
    def _hash_password(password, salt=None):
        salt = salt or os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
        return salt.hex() + "$" + digest.hex()

    def _get_setting(self, key):
        with db_connection(self.db_path) as conn:
            row = conn.cursor().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def _set_setting(self, key, value):
        with db_connection(self.db_path) as conn:
            conn.cursor().execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))

    def vault_has_password(self):
        return bool(self._get_setting("vault_password"))

    def _check_vault_password(self, password):
        stored = self._get_setting("vault_password")
        if not stored or "$" not in stored:
            return False
        salt_hex = stored.split("$", 1)[0]
        try:
            candidate = self._hash_password(password, bytes.fromhex(salt_hex))
        except ValueError:
            return False
        return hmac.compare_digest(candidate, stored)

    def on_tab_change(self):
        # Tresor automatisch sperren, sobald der Tab verlassen wird
        if self.tabview.get() != "Tresor" and self.vault_unlocked:
            self.show_vault_locked()

    def setup_vault_tab(self):
        self.vault_container = ctk.CTkFrame(self.tab_tresor, fg_color="transparent")
        self.vault_container.pack(fill="both", expand=True)
        self.show_vault_locked()

    def _clear_vault_container(self):
        for w in self.vault_container.winfo_children():
            w.destroy()

    def show_vault_locked(self):
        self.vault_unlocked = False
        self.vault_selected = {}
        self._clear_vault_container()

        box = ctk.CTkFrame(self.vault_container, fg_color="#2a2a2b", corner_radius=12)
        box.place(relx=0.5, rely=0.4, anchor="center")

        ctk.CTkLabel(box, text="🔒 TRESOR", font=("Arial", 24, "bold"), text_color="#a855f7").pack(padx=60, pady=(30, 10))

        first_time = not self.vault_has_password()
        info = "Lege ein Passwort für deinen Tresor fest." if first_time else "Dieser Bereich ist gesperrt."
        ctk.CTkLabel(box, text=info, text_color="#a0a0a0").pack(padx=40, pady=(0, 15))

        self.vault_pw1 = ctk.CTkEntry(box, show="•", width=260, placeholder_text="Passwort")
        self.vault_pw1.pack(pady=5)
        self.vault_pw2 = None

        if first_time:
            self.vault_pw2 = ctk.CTkEntry(box, show="•", width=260, placeholder_text="Passwort wiederholen")
            self.vault_pw2.pack(pady=5)
            self.vault_pw1.bind("<Return>", lambda e: self.vault_pw2.focus_set())
            self.vault_pw2.bind("<Return>", lambda e: self.vault_submit())
            ctk.CTkLabel(
                box,
                text="Hinweis: Die Bilder werden im Programm versteckt,\naber nicht verschlüsselt.",
                font=("Arial", 11), text_color="#f59e0b"
            ).pack(pady=(8, 0))
        else:
            self.vault_pw1.bind("<Return>", lambda e: self.vault_submit())

        btn_text = "Passwort festlegen" if first_time else "Entsperren"
        ctk.CTkButton(box, text=btn_text, fg_color="#8b5cf6", hover_color="#7c3aed", command=self.vault_submit).pack(pady=(15, 30))

    def vault_submit(self):
        pw = self.vault_pw1.get()

        if self.vault_pw2 is not None:
            if len(pw) < 4:
                messagebox.showwarning("Tresor", "Das Passwort muss mindestens 4 Zeichen lang sein.")
                return
            if pw != self.vault_pw2.get():
                messagebox.showwarning("Tresor", "Die Passwörter stimmen nicht überein.")
                return
            self._set_setting("vault_password", self._hash_password(pw))
            messagebox.showinfo("Tresor", "Passwort festgelegt. Merke es dir gut!")
        elif not self._check_vault_password(pw):
            messagebox.showerror("Tresor", "Falsches Passwort.")
            self.vault_pw1.delete(0, "end")
            return

        self.vault_unlocked = True
        self.vault_page = 1
        self.show_vault_unlocked()

    def show_vault_unlocked(self):
        self._clear_vault_container()

        topbar = ctk.CTkFrame(self.vault_container, fg_color="#2a2a2b")
        topbar.pack(fill="x", padx=10, pady=(0, 5))

        ctk.CTkLabel(topbar, text="🔓 TRESOR", font=("Arial", 18, "bold"), text_color="#a855f7").pack(side="left", padx=15, pady=10)
        self.lbl_vault_count = ctk.CTkLabel(topbar, text="0 Bilder", text_color="#a0a0a0")
        self.lbl_vault_count.pack(side="left", padx=10)

        ctk.CTkButton(topbar, text="🔒 Sperren", width=100, fg_color="#7c3aed", hover_color="#6d28d9", command=self.show_vault_locked).pack(side="right", padx=10)
        ctk.CTkButton(topbar, text="Passwort ändern", width=130, fg_color="#4b5563", command=self.change_vault_password).pack(side="right", padx=5)

        action_bar = ctk.CTkFrame(self.vault_container, fg_color="#2a2a2b")
        action_bar.pack(fill="x", padx=10, pady=(0, 5))

        self.vault_select_all_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(action_bar, text="Alle/Keine auswählen", variable=self.vault_select_all_var, command=self.vault_toggle_select_all).pack(side="left", padx=10, pady=10)

        ctk.CTkButton(action_bar, text="🗑 Ausgewählte löschen", width=150, fg_color="#ef4444", hover_color="#b91c1c", command=self.vault_delete).pack(side="right", padx=10, pady=10)
        ctk.CTkButton(action_bar, text="Aus Tresor holen ➔ Galerie", width=190, fg_color="#3b82f6", command=self.vault_release).pack(side="right", padx=5, pady=10)

        self.vault_gallery = ctk.CTkScrollableFrame(self.vault_container)
        self.vault_gallery.pack(fill="both", expand=True, padx=10, pady=5)

        pag = ctk.CTkFrame(self.vault_container, fg_color="transparent")
        pag.pack(fill="x", pady=5)
        ctk.CTkButton(pag, text="< Vorherige", width=120, command=self.vault_prev_page).pack(side="left", padx=10)
        self.lbl_vault_page = ctk.CTkLabel(pag, text="Seite 1 von 1", font=("Arial", 14, "bold"))
        self.lbl_vault_page.pack(side="left", expand=True)
        ctk.CTkButton(pag, text="Nächste >", width=120, command=self.vault_next_page).pack(side="right", padx=10)

        self.load_vault()

    def load_vault(self):
        if not self.vault_unlocked:
            return

        for w in self.vault_gallery.winfo_children():
            w.destroy()
        self.vault_selected = {}
        self.vault_select_all_var.set(False)

        columns = 4
        self.vault_gallery.grid_columnconfigure(0, weight=1)
        self.vault_gallery.grid_columnconfigure(columns + 1, weight=1)

        with db_connection(self.db_path) as conn:
            c = conn.cursor()
            total = c.execute("SELECT COUNT(*) FROM entries WHERE is_vault = 1").fetchone()[0]

            self.vault_total_pages = math.ceil(total / self.items_per_page) if total > 0 else 1
            if self.vault_page > self.vault_total_pages:
                self.vault_page = self.vault_total_pages
            offset = (self.vault_page - 1) * self.items_per_page

            entries = c.execute(
                "SELECT id, prompt, image_path FROM entries WHERE is_vault = 1 "
                "ORDER BY CAST(id AS INTEGER) DESC, id DESC LIMIT ? OFFSET ?",
                (self.items_per_page, offset)
            ).fetchall()

        self.lbl_vault_count.configure(text=f"{total} Bilder")
        self.lbl_vault_page.configure(text=f"Seite {self.vault_page} von {self.vault_total_pages}")

        if not entries:
            ctk.CTkLabel(
                self.vault_gallery,
                text="Der Tresor ist leer.\nMarkiere Bilder in der Galerie und klicke auf „🔒 In Tresor“.",
                font=("Arial", 14), text_color="#a0a0a0"
            ).grid(row=0, column=1, columnspan=columns, pady=40)
            return

        for i, (eid, prompt_text, img_path) in enumerate(entries):
            row = i // columns
            col = (i % columns) + 1

            card = ctk.CTkFrame(self.vault_gallery, width=200, height=265, corner_radius=10)
            card.grid(row=row, column=col, padx=15, pady=15, sticky="n")
            card.grid_propagate(False)

            top_row = ctk.CTkFrame(card, fg_color="transparent", height=24)
            top_row.pack(fill="x", padx=5, pady=(5, 0))
            top_row.pack_propagate(False)

            chk_var = ctk.BooleanVar(value=False)
            self.vault_selected[eid] = chk_var
            ctk.CTkCheckBox(top_row, text="", variable=chk_var, width=24, height=24).pack(side="left")
            ctk.CTkLabel(top_row, text="🔒", font=("Arial", 11)).pack(side="right")

            abs_img_path = resolve_path(self.data_path, img_path)
            if abs_img_path and os.path.exists(abs_img_path):
                try:
                    img = load_thumbnail(abs_img_path, max_size=(360, 360), display_size=(180, 180))
                    ctk.CTkButton(card, image=img, text="", fg_color="transparent", width=180, height=180, command=lambda e=eid: self.open_detail_view(e)).pack(pady=(5, 0))
                except Exception as e:
                    logging.warning("Tresor-Bild konnte nicht geladen werden (%s): %s", abs_img_path, e)

            safe_p = str(prompt_text or "")
            short_p = (safe_p.replace("\n", " ")[:20] + "..") if len(safe_p) > 20 else safe_p
            ctk.CTkLabel(card, text=short_p, font=("Arial", 11), text_color="gray").pack(pady=5)

    def vault_toggle_select_all(self):
        is_selected = self.vault_select_all_var.get()
        for var in self.vault_selected.values():
            var.set(is_selected)

    def _vault_selected_ids(self):
        return [eid for eid, var in self.vault_selected.items() if var.get()]

    def vault_prev_page(self):
        if self.vault_page > 1:
            self.vault_page -= 1
            self.load_vault()

    def vault_next_page(self):
        if self.vault_page < getattr(self, 'vault_total_pages', 1):
            self.vault_page += 1
            self.load_vault()

    def vault_release(self):
        ids = self._vault_selected_ids()
        if not ids:
            messagebox.showwarning("Hinweis", "Du hast keine Bilder markiert!")
            return
        with db_connection(self.db_path) as conn:
            placeholders = ",".join(["?"] * len(ids))
            conn.cursor().execute(f"UPDATE entries SET is_vault=0 WHERE id IN ({placeholders})", ids)
        self.load_gallery()

    def vault_delete(self):
        ids = self._vault_selected_ids()
        if not ids:
            messagebox.showwarning("Hinweis", "Du hast keine Bilder markiert!")
            return
        if messagebox.askyesno("Löschen", f"Möchtest du die {len(ids)} ausgewählten Bilder endgültig löschen?"):
            self.delete_entries_with_files(ids)
            self.load_gallery()

    def change_vault_password(self):
        win = ctk.CTkToplevel(self)
        win.title("Tresor-Passwort ändern")
        win.geometry("360x300")
        win.resizable(False, False)
        win.after(10, win.lift)
        win.grab_set()

        ctk.CTkLabel(win, text="Passwort ändern", font=("Arial", 16, "bold")).pack(pady=(20, 10))
        old_e = ctk.CTkEntry(win, show="•", width=260, placeholder_text="Aktuelles Passwort")
        old_e.pack(pady=5)
        new1_e = ctk.CTkEntry(win, show="•", width=260, placeholder_text="Neues Passwort")
        new1_e.pack(pady=5)
        new2_e = ctk.CTkEntry(win, show="•", width=260, placeholder_text="Neues Passwort wiederholen")
        new2_e.pack(pady=5)

        def do_change():
            if not self._check_vault_password(old_e.get()):
                messagebox.showerror("Tresor", "Das aktuelle Passwort ist falsch.", parent=win)
                return
            new_pw = new1_e.get()
            if len(new_pw) < 4:
                messagebox.showwarning("Tresor", "Das neue Passwort muss mindestens 4 Zeichen lang sein.", parent=win)
                return
            if new_pw != new2_e.get():
                messagebox.showwarning("Tresor", "Die neuen Passwörter stimmen nicht überein.", parent=win)
                return
            self._set_setting("vault_password", self._hash_password(new_pw))
            messagebox.showinfo("Tresor", "Passwort geändert.", parent=win)
            win.destroy()

        ctk.CTkButton(win, text="Speichern", fg_color="#8b5cf6", hover_color="#7c3aed", command=do_change).pack(pady=20)

    # ==========================================
    # MODUL 5: SYSTEM & BACKUP
    # ==========================================
    def setup_system_tab(self):
        self.status_lbl = ctk.CTkLabel(self.tab_system, text="System bereit.", text_color="gray")
        self.status_lbl.pack(pady=20)

        btn_backup = ctk.CTkButton(self.tab_system, text="Vollständiges Backup erstellen (.zip)", fg_color="#8b5cf6", hover_color="#7c3aed", command=self.create_full_backup)
        btn_backup.pack(pady=10)

        btn_import = ctk.CTkButton(self.tab_system, text="Altes JSON Migrieren", command=self.start_import)
        btn_import.pack(pady=10)

        btn_dupe = ctk.CTkButton(self.tab_system, text="Suche ähnliche Duplikate", fg_color="#f59e0b", command=lambda: DuplicateWindow(self, self.db_path, self.data_path))
        btn_dupe.pack(pady=10)

        self.prog = ctk.CTkProgressBar(self.tab_system, width=400)
        self.prog.set(0)

    def create_full_backup(self):
        save_path = filedialog.asksaveasfilename(
            defaultextension=".zip",
            filetypes=[("ZIP Archive", "*.zip")],
            initialfile=f"PromptArchiv_Backup_{datetime.now().strftime('%Y-%m-%d')}.zip"
        )
        if not save_path:
            return

        def do_backup():
            self.after(0, lambda: self.status_lbl.configure(text="Erstelle Backup... Bitte warten.", text_color="#f59e0b"))
            self.after(0, lambda: self.prog.pack(pady=20))
            self.after(0, lambda: self.prog.set(0.05))

            try:
                files_to_zip = []
                if os.path.exists(self.db_path):
                    files_to_zip.append((self.db_path, "prompt_archiv.db"))

                for folder_name, folder_path in [("Archiv_Bilder", self.export_folder), ("LoRA_Alben", self.lora_folder)]:
                    if os.path.exists(folder_path):
                        for root, _, filenames in os.walk(folder_path):
                            for fn in filenames:
                                full_p = os.path.join(root, fn)
                                rel_p = os.path.relpath(full_p, self.data_path)
                                files_to_zip.append((full_p, rel_p))

                total = max(len(files_to_zip), 1)
                with zipfile.ZipFile(save_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for idx, (full_p, arcname) in enumerate(files_to_zip, 1):
                        zf.write(full_p, arcname)
                        if idx % 10 == 0 or idx == total:
                            progress = idx / total
                            self.after(0, lambda p=progress: self.prog.set(p))

                self.after(0, lambda: self.status_lbl.configure(text="Backup erfolgreich erstellt!", text_color="#10b981"))
                self.after(0, lambda p=save_path: messagebox.showinfo("Backup", f"Vollständiges Backup wurde gespeichert unter:\n{p}"))

            except Exception as e:
                logging.exception("Fehler beim Backup")
                err_msg = str(e)
                self.after(0, lambda: self.status_lbl.configure(text="Fehler beim Backup!", text_color="red"))
                self.after(0, lambda m=err_msg: messagebox.showerror("Fehler", m))
            finally:
                self.after(0, self.prog.pack_forget)

        threading.Thread(target=do_backup, daemon=True).start()

    def start_import(self):
        f = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if f:
            self.prog.set(0)
            self.prog.pack(pady=20)
            threading.Thread(target=self.proc_backup, args=(f,), daemon=True).start()

    def proc_backup(self, fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                data = json.load(f)

            ents = data.get("entries", []) if isinstance(data, dict) else data
            total = max(len(ents), 1)

            with db_connection(self.db_path) as conn:
                c = conn.cursor()
                for i, e in enumerate(ents):
                    raw_id = str(e.get("id") or f"{int(datetime.now().timestamp())}_{uuid.uuid4().hex[:6]}")
                    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_id)

                    rel_path = ""
                    if e.get("image"):
                        b64 = e["image"].split(",", 1)[1] if "," in e["image"] else e["image"]
                        filename = f"bild_{safe_id}.webp"
                        target_abs = os.path.join(self.export_folder, filename)
                        rel_path = os.path.join("Archiv_Bilder", filename)
                        with open(target_abs, "wb") as img_f:
                            img_f.write(base64.b64decode(b64))

                    c.execute(
                        "INSERT OR REPLACE INTO entries (id, prompt, notes, date, image_path, category) VALUES (?,?,?,?,?,?)",
                        (safe_id, e.get("prompt", ""), e.get("notes", ""), e.get("date", ""), rel_path, e.get("category", ""))
                    )
                    prog_val = (i + 1) / total
                    self.after(0, lambda p=prog_val: self.prog.set(p))

            self.after(0, self.load_gallery)
            self.after(0, lambda: self.status_lbl.configure(text="Import erfolgreich!", text_color="#34d399"))

        except Exception as ex:
            logging.exception("Fehler beim JSON-Import")
            err_msg = str(ex)
            self.after(0, lambda: self.status_lbl.configure(text="Fehler beim Import!", text_color="red"))
            self.after(0, lambda m=err_msg: messagebox.showerror("Fehler", m))
        finally:
            self.after(0, self.prog.pack_forget)


# ==========================================
# ZUSATZ-FENSTER
# ==========================================
class ImagePreviewWindow(ctk.CTkToplevel):
    def __init__(self, parent, ip):
        super().__init__(parent)
        self.title("Vorschau")
        self.geometry("800x850")
        self.after(10, self.lift)

        if ip and os.path.exists(ip):
            try:
                self.ctk_img = load_thumbnail(ip, max_size=(750, 750), display_size=(750, 750))
                ctk.CTkLabel(self, image=self.ctk_img, text="").pack(expand=True, padx=20, pady=20)
            except Exception as e:
                logging.warning("Großvorschau fehlgeschlagen (%s): %s", ip, e)


class DetailWindow(ctk.CTkToplevel):
    def __init__(self, parent, eid, dbp, data_path):
        super().__init__(parent)
        self.title("Details & Export")
        self.geometry("650x900")
        self.after(10, self.lift)
        self.dbp = dbp
        self.eid = eid
        self.data_path = data_path

        with db_connection(dbp) as conn:
            c = conn.cursor()
            self.data = c.execute("SELECT prompt, notes, image_path, date, category FROM entries WHERE id=?", (eid,)).fetchone()
            cats = c.execute("SELECT name FROM category_list ORDER BY name ASC").fetchall()

        if self.data:
            self.abs_img_path = resolve_path(self.data_path, self.data[2])
            if self.abs_img_path and os.path.exists(self.abs_img_path):
                try:
                    ctk_img = load_thumbnail(self.abs_img_path, max_size=(700, 700), display_size=(350, 350))
                    ctk.CTkLabel(self, image=ctk_img, text="").pack(pady=10)
                except Exception as e:
                    logging.warning("Detailbild konnte nicht geladen werden (%s): %s", self.abs_img_path, e)

            ctk.CTkLabel(self, text="Kategorie:", font=("Arial", 12, "bold")).pack(anchor="w", padx=40)
            self.cv = ctk.StringVar(value=self.data[4] or "Nicht zugeordnet")
            ctk.CTkOptionMenu(self, variable=self.cv, values=["Nicht zugeordnet"] + [r[0] for r in cats]).pack(fill="x", padx=40, pady=5)

            ctk.CTkLabel(self, text="Prompt:", font=("Arial", 12, "bold")).pack(anchor="w", padx=40)

            self.tp = ctk.CTkTextbox(self, height=150, font=("Consolas", 13), fg_color="#1e1e1f", text_color="#d4d4d8")
            self.tp.pack(fill="x", padx=40, pady=(5, 0))
            self.tp.insert("0.0", str(self.data[0] or ""))

            self.lbl_char_detail = ctk.CTkLabel(self, text="Zeichen: 0", font=("Arial", 11, "bold"), text_color="#a0a0a0")
            self.lbl_char_detail.pack(anchor="e", padx=40, pady=(0, 5))
            self.tp.bind("<KeyRelease>", self.update_char_count_detail)
            self.update_char_count_detail()

            ctk.CTkLabel(self, text="Notizen:", font=("Arial", 12, "bold")).pack(anchor="w", padx=40)
            self.tn = ctk.CTkTextbox(self, height=100)
            self.tn.pack(fill="x", padx=40, pady=5)
            self.tn.insert("0.0", str(self.data[1] or ""))

            ctk.CTkLabel(self, text=f"Erstellt am: {self.data[3]}", text_color="gray").pack(pady=5)

            f = ctk.CTkFrame(self, fg_color="transparent")
            f.pack(pady=20)

            ctk.CTkButton(f, text="Kopieren", width=90, command=self.copy).pack(side="left", padx=5)
            ctk.CTkButton(f, text="Speichern", width=90, fg_color="#10b981", command=self.save).pack(side="left", padx=5)
            ctk.CTkButton(f, text="PDF Export", width=90, fg_color="#8b5cf6", command=self.pdf).pack(side="left", padx=5)
            ctk.CTkButton(f, text="Löschen", width=90, fg_color="#ef4444", command=self.delete).pack(side="left", padx=5)

    def update_char_count_detail(self, event=None):
        count = len(self.tp.get("0.0", "end-1c"))
        self.lbl_char_detail.configure(text=f"Zeichen: {count}")

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.tp.get("0.0", "end-1c"))
        messagebox.showinfo("Info", "Kopiert!")

    def save(self):
        nc = "" if self.cv.get() == "Nicht zugeordnet" else self.cv.get()
        with db_connection(self.dbp) as conn:
            conn.cursor().execute(
                "UPDATE entries SET prompt=?, notes=?, category=? WHERE id=?",
                (self.tp.get("0.0", "end-1c").strip(), self.tn.get("0.0", "end-1c").strip(), nc, self.eid)
            )
        if self.master and hasattr(self.master, 'load_gallery'):
            self.master.load_gallery()
        self.destroy()

    def delete(self):
        if messagebox.askyesno("Löschen", "Sicher?"):
            if getattr(self, 'abs_img_path', None) and os.path.exists(self.abs_img_path):
                try:
                    os.remove(self.abs_img_path)
                except OSError as e:
                    logging.warning("Datei konnte nicht gelöscht werden (%s): %s", self.abs_img_path, e)

            with db_connection(self.dbp) as conn:
                conn.cursor().execute("DELETE FROM entries WHERE id=?", (self.eid,))

            if self.master and hasattr(self.master, 'load_gallery'):
                self.master.load_gallery()
            self.destroy()

    def pdf(self):
        sp = filedialog.asksaveasfilename(defaultextension=".pdf", initialfile=f"Prompt_{self.eid}.pdf")
        if not sp:
            return

        temp_img_path = None
        try:
            pdf = FPDF()
            pdf.add_page()

            # Unicode-fähige Windows-Schrift laden, sonst Fallback auf Helvetica
            font_family = "Helvetica"
            use_unicode = False
            win_arial = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "arial.ttf")
            win_arial_bold = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "arialbd.ttf")
            if os.path.exists(win_arial):
                try:
                    pdf.add_font("WinArial", "", win_arial)
                    pdf.add_font("WinArial", "B", win_arial_bold if os.path.exists(win_arial_bold) else win_arial)
                    font_family = "WinArial"
                    use_unicode = True
                except Exception:
                    pass

            fmt = (lambda s: str(s or "")) if use_unicode else safe_pdf_text

            pdf.set_font(font_family, "B", 16)
            pdf.cell(0, 10, "KI-Prompt Export", new_x="LMARGIN", new_y="NEXT", align="C")
            pdf.ln(6)

            if getattr(self, 'abs_img_path', None) and os.path.exists(self.abs_img_path):
                with Image.open(self.abs_img_path) as img:
                    img = ImageOps.exif_transpose(img).convert("RGB")
                    iw, ih = img.size
                    # Bild sauber in max. 150 mm Breite x 130 mm Höhe einpassen
                    scale = min(150.0 / max(iw, 1), 130.0 / max(ih, 1))
                    draw_w = iw * scale
                    draw_h = ih * scale

                    # Immer als temporäres JPEG speichern (löst auch WebP-Inkompatibilität)
                    tmp_fd, temp_img_path = tempfile.mkstemp(suffix=".jpg")
                    os.close(tmp_fd)
                    img.save(temp_img_path, format="JPEG", quality=92)

                x_pos = (pdf.w - draw_w) / 2
                pdf.image(temp_img_path, x=x_pos, w=draw_w, h=draw_h)
                pdf.ln(8)

            pdf.set_font(font_family, "B", 12)
            pdf.cell(0, 8, fmt(f"Kategorie: {self.cv.get()}"), new_x="LMARGIN", new_y="NEXT")
            pdf.cell(0, 8, fmt(f"Datum: {self.data[3]}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(4)

            pdf.cell(0, 8, "Prompt:", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font(font_family, "", 11)
            pdf.multi_cell(0, 6.5, fmt(self.tp.get("0.0", "end-1c").strip()))
            pdf.ln(4)

            n = self.tn.get("0.0", "end-1c").strip()
            if n:
                pdf.set_font(font_family, "B", 12)
                pdf.cell(0, 8, "Notizen:", new_x="LMARGIN", new_y="NEXT")
                pdf.set_font(font_family, "", 11)
                pdf.multi_cell(0, 6.5, fmt(n))

            pdf.output(sp)
            messagebox.showinfo("Erfolg", "PDF gespeichert!")
        except Exception as ex:
            logging.exception("PDF-Export fehlgeschlagen")
            messagebox.showerror("Fehler", str(ex))
        finally:
            if temp_img_path and os.path.exists(temp_img_path):
                try:
                    os.remove(temp_img_path)
                except OSError:
                    pass


# ==========================================
# INTELLIGENTER DUPLIKAT-SCANNER MIT OPTIMIERUNG
# ==========================================
class DuplicateWindow(ctk.CTkToplevel):
    def __init__(self, parent, db_path, data_path):
        super().__init__(parent)
        self.title("Fuzzy Duplikat-Scanner")
        self.geometry("1000x800")
        self.db_path = db_path
        self.data_path = data_path
        self.after(10, self.lift)

        ctk.CTkLabel(self, text="Potenzielle Duplikate (> 85% Ähnlichkeit)", font=("Arial", 20, "bold"), text_color="#f59e0b").pack(pady=15)

        self.loading_label = ctk.CTkLabel(self, text="Suche läuft... Bitte kurz warten.", font=("Arial", 16))
        self.loading_label.pack(pady=40)

        self.scroll = ctk.CTkScrollableFrame(self)
        self.start_scan()

    def start_scan(self):
        self.scroll.pack_forget()
        self.loading_label.configure(text="Suche läuft... Bitte kurz warten.", text_color="white")
        self.loading_label.pack(pady=40)
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self):
        try:
            with db_connection(self.db_path) as conn:
                raw_ents = conn.cursor().execute(
                    "SELECT id, prompt, image_path, date FROM entries WHERE prompt IS NOT NULL AND prompt != '' "
                    "AND (is_vault IS NULL OR is_vault = 0)"
                ).fetchall()

            r_threshold = 0.85
            min_text_length = 15

            processed_ents = []
            for eid, prompt, ip, date in raw_ents:
                processed_ents.append({
                    'eid': eid,
                    'orig_prompt': prompt,
                    'norm_prompt': str(prompt or "").lower().strip(),
                    'ip': ip,
                    'date': date,
                    'is_matched': False
                })

            processed_ents.sort(key=lambda x: len(x['norm_prompt']))

            seen_for_groups = set()
            groups = []
            num_ents = len(processed_ents)

            for i in range(num_ents):
                base_ent = processed_ents[i]

                if base_ent['eid'] in seen_for_groups or base_ent['is_matched']:
                    continue

                norm_prompt_i = base_ent['norm_prompt']
                len_i = len(norm_prompt_i)

                if len_i < min_text_length:
                    continue

                grp_items = [{**base_ent, 'match_info': 'ORIGINAL'}]

                for j in range(i + 1, num_ents):
                    match_ent = processed_ents[j]

                    if match_ent['eid'] in seen_for_groups or match_ent['is_matched']:
                        continue

                    norm_prompt_j = match_ent['norm_prompt']
                    len_j = len(norm_prompt_j)

                    # Exakte mathematische Obergrenze für SequenceMatcher.ratio()
                    if (2 * len_i) / (len_i + len_j) <= r_threshold:
                        break

                    sm = difflib.SequenceMatcher(None, norm_prompt_i, norm_prompt_j)
                    if sm.real_quick_ratio() <= r_threshold or sm.quick_ratio() <= r_threshold:
                        continue

                    ratio = sm.ratio()
                    if ratio > r_threshold:
                        match_ent['is_matched'] = True
                        seen_for_groups.add(match_ent['eid'])
                        grp_items.append({**match_ent, 'match_info': f"{int(ratio * 100)}% Match"})

                if len(grp_items) > 1:
                    groups.append(grp_items)
                    seen_for_groups.add(base_ent['eid'])

            if self.winfo_exists():
                self.after(0, self._render_duplicates, groups)
        except Exception as e:
            logging.exception("Fehler im Duplikat-Scanner")
            err_msg = str(e)
            if self.winfo_exists():
                self.after(0, lambda m=err_msg: self.loading_label.configure(text=f"Fehler beim Scan: {m}", text_color="red"))

    def _render_duplicates(self, groups):
        if not self.winfo_exists():
            return

        for w in self.scroll.winfo_children():
            w.destroy()

        self.loading_label.pack_forget()
        self.scroll.pack(fill="both", expand=True, padx=20, pady=10)

        if not groups:
            ctk.CTkLabel(self.scroll, text="Keine Duplikate gefunden! Dein Archiv ist sauber.", font=("Arial", 16), text_color="#10b981").pack(pady=40)
            return

        for g in groups:
            gf = ctk.CTkFrame(self.scroll, fg_color="#2a2a2b", corner_radius=10)
            gf.pack(fill="x", pady=10, padx=5)

            orig_data = g[0]
            safe_prompt = str(orig_data['norm_prompt'] or "")
            short_p = safe_prompt[:150] + "..." if len(safe_prompt) > 150 else safe_prompt

            ctk.CTkLabel(gf, text=f"Basis-Prompt: {short_p}", font=("Arial", 12, "bold"), text_color="#60a5fa", wraplength=850, justify="left").pack(anchor="w", padx=10, pady=10)

            img_f = ctk.CTkFrame(gf, fg_color="transparent")
            img_f.pack(fill="x", padx=10, pady=(0, 10))

            for item in g:
                perc_txt = item['match_info']
                card = ctk.CTkFrame(img_f, width=170)
                card.pack(side="left", padx=10)

                abs_ip = resolve_path(self.data_path, item['ip'])
                if abs_ip and os.path.exists(abs_ip):
                    try:
                        ctk_img = load_thumbnail(abs_ip, max_size=(260, 260), display_size=(130, 130))
                        ctk.CTkLabel(card, image=ctk_img, text="").pack(pady=5)
                    except Exception as e:
                        logging.warning("Duplikat-Bild konnte nicht geladen werden (%s): %s", abs_ip, e)

                ctk.CTkLabel(card, text=perc_txt, font=("Arial", 10, "bold"), text_color="#f59e0b").pack()
                ctk.CTkLabel(card, text=f"{item['date']}", font=("Arial", 9), text_color="gray").pack()
                ctk.CTkButton(card, text="Löschen", fg_color="#ef4444", height=22, command=lambda i=item['eid'], p=abs_ip: self.delete_dupe(i, p)).pack(pady=5)

    def delete_dupe(self, eid, abs_ip):
        if messagebox.askyesno("Löschen", "Sicher?"):
            if abs_ip and os.path.exists(abs_ip):
                try:
                    os.remove(abs_ip)
                except OSError as e:
                    logging.warning("Duplikat-Datei konnte nicht gelöscht werden (%s): %s", abs_ip, e)

            with db_connection(self.db_path) as conn:
                conn.cursor().execute("DELETE FROM entries WHERE id=?", (eid,))

            self.start_scan()
            if self.master and hasattr(self.master, 'load_gallery'):
                self.master.load_gallery()


if __name__ == "__main__":
    app = PromptArchivApp()
    app.mainloop()

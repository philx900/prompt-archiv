# Prompt Archiv – Alpha 2

**🇩🇪 Deutsch** · [🇬🇧 English](#-english)

Ein Desktop-Tool (Python / CustomTkinter) zum Archivieren, Durchsuchen und Organisieren von KI-generierten Bildern samt ihren Prompts – mit Prompt-Baukasten, LoRA-Trainingsalben, Duplikat-Scanner und 1-Klick-Backup.

> ⚠️ **Alpha-Version:** Funktioniert, kann aber noch Fehler enthalten. Mach regelmässig Backups (Tab „System & Import“).

## Funktionen

- **Galerie & Archiv** – Bilder mit Prompt, Notizen und Kategorie speichern; Suche, Seitenansicht (100 pro Seite), Massen-Löschen und -Verschieben, PDF-Export einzelner Einträge.
- **Automatische Metadaten-Erkennung** – liest Prompts direkt aus Bildern von **Fooocus**, **Automatic1111 / Forge** und **ComfyUI**.
- **Prompt Creator** – Baukasten für Kamerawinkel, Pose, Outfit, Licht, Effekte, Stimmung, Hintergrund und Format; eigene Optionen lassen sich dauerhaft hinzufügen.
- **LoRA Training Studio** – Fotoalben für Trainingsdaten anlegen, Bilder in Grossansicht prüfen und als ZIP exportieren.
- **Tresor** – private oder anstößige Bilder per Massenaktion in einen passwortgeschützten Bereich verschieben; sperrt sich automatisch beim Tab-Wechsel. *(Hinweis: Die Bilder werden im Programm versteckt, nicht verschlüsselt.)*
- **Wartung** – Fuzzy-Duplikat-Scanner (> 85 % Prompt-Ähnlichkeit), vollständiges ZIP-Backup, Import alter JSON-Archive.

## Installation

Voraussetzung: **Python 3.10+**

```bash
git clone https://github.com/philx900/prompt-archiv.git
cd prompt-archiv
pip install -r requirements.txt
python prompt_archiv.py
```

Optional: Lege eine `logo.png` (oder `logo.jpg`) neben das Skript, dann erscheint sie im Titel und auf dem Startbildschirm.

📖 **Schritt-für-Schritt-Anleitung für Einsteiger** (Installation, Logo, EXE-Erstellung): [ANLEITUNG.md](ANLEITUNG.md)

### Als .exe bauen (Windows, optional)

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --collect-all customtkinter prompt_archiv.py
```

## Datenspeicherung

Alle Daten bleiben lokal im Programmordner:

| Datei / Ordner | Inhalt |
|---|---|
| `prompt_archiv.db` | SQLite-Datenbank (Prompts, Notizen, Kategorien, Alben) |
| `Archiv_Bilder/` | Kopien der archivierten Bilder |
| `LoRA_Alben/` | Bilder der LoRA-Trainingsalben |
| `app.log` | Fehlerprotokoll |

Diese Dateien sind per `.gitignore` von Git ausgeschlossen – deine persönlichen Bilder landen also nicht versehentlich im Repository.

## Lizenz

[MIT](LICENSE) © 2026 BlackCrow X900

---

## 🇬🇧 English

A desktop tool (Python / CustomTkinter) for archiving, searching and organizing AI-generated images together with their prompts – including a prompt builder, LoRA training albums, a duplicate scanner and one-click backups.

> ⚠️ **Alpha release:** It works, but bugs are possible. Make regular backups ("System & Import" tab). The user interface is currently in German.

### Features

- **Gallery & archive** – store images with prompt, notes and category; search, pagination (100 per page), bulk delete/move, PDF export of single entries.
- **Automatic metadata detection** – reads prompts straight from images made with **Fooocus**, **Automatic1111 / Forge** and **ComfyUI**.
- **Prompt Creator** – building blocks for camera angle, pose, outfit, lighting, effects, mood, background and aspect ratio; add your own options permanently.
- **LoRA Training Studio** – create albums of training images, inspect them in a large preview and export them as ZIP.
- **Vault** – move private or explicit images into a password-protected area via bulk action; locks automatically when you switch tabs. *(Note: images are hidden inside the app, not encrypted.)*
- **Maintenance** – fuzzy duplicate scanner (> 85 % prompt similarity), full ZIP backup, import of legacy JSON archives.

### Installation

Requires **Python 3.10+**

```bash
git clone https://github.com/philx900/prompt-archiv.git
cd prompt-archiv
pip install -r requirements.txt
python prompt_archiv.py
```

Optional: put a `logo.png` (or `logo.jpg`) next to the script to show it in the title bar and on the home screen.

📖 A beginner-friendly step-by-step guide (in German) is available in [ANLEITUNG.md](ANLEITUNG.md).

### Data storage

Everything stays local in the program folder (`prompt_archiv.db`, `Archiv_Bilder/`, `LoRA_Alben/`, `app.log`). These are excluded via `.gitignore`.

### License

[MIT](LICENSE) © 2026 BlackCrow X900
# Prompt Archiv – Alpha 2

**🇩🇪 Deutsch** · [🇬🇧 English](#-english)

Ein Desktop-Tool (Python / CustomTkinter) zum Archivieren, Durchsuchen und Organisieren von KI-generierten Bildern samt ihren Prompts – mit Prompt-Baukasten, LoRA-Trainingsalben, Duplikat-Scanner und 1-Klick-Backup.

> ⚠️ **Alpha-Version:** Funktioniert, kann aber noch Fehler enthalten. Mach regelmässig Backups (Tab „System & Import“).

## Funktionen

- **Galerie & Archiv** – Bilder mit Prompt, Notizen und Kategorie speichern; Suche, Seitenansicht (100 pro Seite), Massen-Löschen und -Verschieben, PDF-Export einzelner Einträge.
- **Automatische Metadaten-Erkennung** – liest Prompts direkt aus Bildern von **Fooocus**, **Automatic1111 / Forge** und **ComfyUI**.
- **Prompt Creator** – Baukasten für Kamerawinkel, Pose, Outfit, Licht, Effekte, Stimmung, Hintergrund und Format; eigene Optionen lassen sich dauerhaft hinzufügen.
- **LoRA Training Studio** – Fotoalben für Trainingsdaten anlegen, Bilder in Grossansicht prüfen und als ZIP exportieren.
- **Wartung** – Fuzzy-Duplikat-Scanner (> 85 % Prompt-Ähnlichkeit), vollständiges ZIP-Backup, Import alter JSON-Archive.

## Installation

Voraussetzung: **Python 3.10+**

```bash
git clone https://github.com/philx900/prompt-archiv.git
cd prompt-archiv
pip install -r requirements.txt
python prompt_archiv.py
```

Optional: Lege eine `logo.png` (oder `logo.jpg`) neben das Skript, dann erscheint sie im Titel und auf dem Startbildschirm.

📖 **Schritt-für-Schritt-Anleitung für Einsteiger** (Installation, Logo, EXE-Erstellung): [ANLEITUNG.md](ANLEITUNG.md)

### Als .exe bauen (Windows, optional)

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --collect-all customtkinter prompt_archiv.py
```

## Datenspeicherung

Alle Daten bleiben lokal im Programmordner:

| Datei / Ordner | Inhalt |
|---|---|
| `prompt_archiv.db` | SQLite-Datenbank (Prompts, Notizen, Kategorien, Alben) |
| `Archiv_Bilder/` | Kopien der archivierten Bilder |
| `LoRA_Alben/` | Bilder der LoRA-Trainingsalben |
| `app.log` | Fehlerprotokoll |

Diese Dateien sind per `.gitignore` von Git ausgeschlossen – deine persönlichen Bilder landen also nicht versehentlich im Repository.

## Lizenz

[MIT](LICENSE) © 2026 BlackCrow X900

---

## 🇬🇧 English

A desktop tool (Python / CustomTkinter) for archiving, searching and organizing AI-generated images together with their prompts – including a prompt builder, LoRA training albums, a duplicate scanner and one-click backups.

> ⚠️ **Alpha release:** It works, but bugs are possible. Make regular backups ("System & Import" tab). The user interface is currently in German.

### Features

- **Gallery & archive** – store images with prompt, notes and category; search, pagination (100 per page), bulk delete/move, PDF export of single entries.
- **Automatic metadata detection** – reads prompts straight from images made with **Fooocus**, **Automatic1111 / Forge** and **ComfyUI**.
- **Prompt Creator** – building blocks for camera angle, pose, outfit, lighting, effects, mood, background and aspect ratio; add your own options permanently.
- **LoRA Training Studio** – create albums of training images, inspect them in a large preview and export them as ZIP.
- **Maintenance** – fuzzy duplicate scanner (> 85 % prompt similarity), full ZIP backup, import of legacy JSON archives.

### Installation

Requires **Python 3.10+**

```bash
git clone https://github.com/philx900/prompt-archiv.git
cd prompt-archiv
pip install -r requirements.txt
python prompt_archiv.py
```

Optional: put a `logo.png` (or `logo.jpg`) next to the script to show it in the title bar and on the home screen.

📖 A beginner-friendly step-by-step guide (in German) is available in [ANLEITUNG.md](ANLEITUNG.md).

### Data storage

Everything stays local in the program folder (`prompt_archiv.db`, `Archiv_Bilder/`, `LoRA_Alben/`, `app.log`). These are excluded via `.gitignore`.

### License

[MIT](LICENSE) © 2026 BlackCrow X900

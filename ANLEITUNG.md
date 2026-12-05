# Anleitung: Installation, Logo & EXE-Erstellung (Windows)

Diese Schritt-für-Schritt-Anleitung richtet sich an Einsteiger. Sie zeigt, wie du das Prompt Archiv startest, ein eigenes Logo einbindest und daraus eine eigenständige `.exe` baust.

> In den Beispielen ist der Projektordner `C:\Prompt Archiv`. Ersetze den Pfad durch deinen eigenen Ordner.

---

## 1. Installation in VS Code

**Voraussetzungen:**

- **Python 3.10 oder neuer** von [python.org](https://www.python.org/downloads/). Beim Installieren unbedingt das Häkchen bei **„Add python.exe to PATH“** setzen.
- **Visual Studio Code** mit der Erweiterung **„Python“** von Microsoft (links in der Seitenleiste auf *Erweiterungen* klicken, „Python“ suchen, installieren).

**Projektordner öffnen:** In VS Code *Datei → Ordner öffnen…* wählen und den Ordner mit `prompt_archiv.py` auswählen. Dann startet das Terminal automatisch im richtigen Ordner.

**Terminal öffnen:** *Ansicht → Terminal* (oder `Strg + Ö`). Unten öffnet sich eine PowerShell.

**Falls nötig, in den Projektordner wechseln:**

```powershell
cd "C:\Prompt Archiv"
```

> Tipp: `cd ` tippen, den Ordner aus dem Explorer ins Terminal ziehen und Enter drücken. Mit `dir prompt_archiv.py` prüfst du, ob du im richtigen Ordner bist.

**Optional – Paketmanager pip aktualisieren:**

```powershell
python -m pip install --upgrade pip
```

**Alle benötigten Pakete installieren:**

```powershell
python -m pip install customtkinter pillow fpdf2 pyinstaller
```

Das installiert `customtkinter` (Oberfläche), `pillow` (Bilder), `fpdf2` (PDF-Export) und `pyinstaller` (EXE-Erstellung).

> Alternativ geht auch `python -m pip install -r requirements.txt pyinstaller` – das installiert dieselben Pakete aus der Datei `requirements.txt`.

**Prüfen, ob alles installiert ist:**

```powershell
python -m pip list
```

In der Liste sollten `customtkinter`, `pillow`, `fpdf2` und `pyinstaller` auftauchen.

> **Fehler „python wurde nicht gefunden“?** Verwende stattdessen den Windows-Starter `py`, z. B. `py -m pip install customtkinter pillow fpdf2 pyinstaller`. Oder installiere Python neu und setze dabei das Häkchen bei „Add python.exe to PATH“. Danach VS Code neu starten.

**Programm direkt testen:**

```powershell
python prompt_archiv.py
```

Oder in VS Code `prompt_archiv.py` öffnen und oben rechts auf das ▶-Symbol (*Run Python File*) klicken.

---

## 2. Eigenes Logo einbinden

Das Programm sucht beim Start nach einer Datei namens `logo.png`, `logo.jpg` oder `logo.jpeg`. Ist keine vorhanden, startet es einfach ohne Logo.

### Variante 1: Logo in den Ordner legen (ohne Neu-Build)

1. Kopiere deine Logo-Datei in den Programmordner (neben `prompt_archiv.py` bzw. die `.exe`).
2. Benenne sie exakt in `logo.png` (bei PNG) oder `logo.jpg` (bei JPG) um.
3. Starte das Programm neu.

**Prüfung:** Das kleine Logo erscheint oben neben „PROMPT ARCHIV | Alpha 2“, das große Logo mittig im Home-Tab.

### Variante 2: Logo fest in die .exe einpacken

So muss keine separate Bilddatei mehr neben der `.exe` liegen:

1. Lege `logo.png` (bzw. `logo.jpg`) vorübergehend in den Projektordner.
2. Führe im Terminal den Build mit `--add-data` aus (bei JPG den Dateinamen anpassen):

```powershell
python -m PyInstaller --noconsole --onefile --collect-all customtkinter --add-data "logo.png;." prompt_archiv.py
```

**Prüfung:** Der Build endet mit `completed successfully`. Danach wird das Logo angezeigt – auch wenn `logo.png` aus dem Ordner entfernt wird.

---

## 3. EXE erstellen

**Standard-Build (ohne eingebettetes Logo):**

```powershell
python -m PyInstaller --noconsole --onefile --collect-all customtkinter prompt_archiv.py
```

**Mit fest eingebettetem Logo:** siehe Variante 2 oben.

Nach dem Build:

1. Öffne den neuen Unterordner `dist`.
2. Verschiebe die fertige `prompt_archiv.exe` in deinen Programmordner (dorthin, wo auch `prompt_archiv.db`, `Archiv_Bilder` und `LoRA_Alben` liegen bzw. entstehen sollen).
3. Die Hilfsordner `build`, `dist` und die Datei `prompt_archiv.spec` kannst du danach löschen.

> Die `.exe` speichert Datenbank und Bilder immer in dem Ordner, in dem sie liegt.

### Die PyInstaller-Parameter erklärt

| Parameter | Bedeutung |
|---|---|
| `--noconsole` | Unterdrückt das schwarze Konsolenfenster im Hintergrund. |
| `--onefile` | Packt die gesamte Anwendung in eine einzige `.exe`. |
| `--collect-all customtkinter` | Bindet die Design-Dateien von CustomTkinter ein, damit die `.exe` beim Start nicht abstürzt. |
| `--add-data "logo.png;."` | Packt die Logo-Datei direkt mit in die `.exe`. |

---

## 4. Technischer Überblick (Alpha 2)

- **Portable relative Pfade:** Bilder werden relativ gespeichert (`Archiv_Bilder\...` bzw. `LoRA_Alben\...`). Beim Start wandelt `migrate_to_relative_paths()` alte feste Laufwerkspfade (z. B. `L:\` oder `I:\`) automatisch um – der Ordner lässt sich also verschieben oder auf einen anderen PC kopieren.
- **Sauberes Löschen:** Beim Entfernen von Einträgen (Massenlöschung, Detailfenster, Duplikat-Scanner) werden auch die zugehörigen Bilddateien gelöscht.
- **Geringer RAM-Verbrauch:** Galerie- und Vorschaubilder werden über `load_thumbnail()` direkt verkleinert geladen, Dateihandles sofort geschlossen.
- **Robuster PDF-Export:** Unter Windows wird Arial mit Unicode-Unterstützung genutzt; falls nicht verfügbar, werden Sonderzeichen automatisch bereinigt.
- **Metadaten-Erkennung:** Prompts werden automatisch aus Bildern von Fooocus, Automatic1111/Forge und ComfyUI gelesen.
- **Tresor:** Einträge werden in der Datenbank markiert (`is_vault`) und aus Galerie, Suche und Duplikat-Scanner ausgeblendet. Das Passwort wird nur als gesalzener PBKDF2-Hash gespeichert, nie im Klartext.
- **Duplikat-Scanner im Hintergrund:** Die Ähnlichkeitssuche läuft in einem eigenen Thread, die Oberfläche friert nicht ein.
- **Weitere Fixes:** kollisionsfreie IDs beim LoRA-Massenimport, korrekte numerische Sortierung (`CAST(id AS INTEGER)`), saubere ZIP-Pfade und ein Fehlerprotokoll in `app.log`.
# Anleitung: Installation, Logo & EXE-Erstellung (Windows)

Diese Schritt-für-Schritt-Anleitung richtet sich an Einsteiger. Sie zeigt, wie du das Prompt Archiv startest, ein eigenes Logo einbindest und daraus eine eigenständige `.exe` baust.

> In den Beispielen ist der Projektordner `C:\Prompt Archiv`. Ersetze den Pfad durch deinen eigenen Ordner.

---

## 1. Installation in VS Code

**Voraussetzungen:**

- **Python 3.10 oder neuer** von [python.org](https://www.python.org/downloads/). Beim Installieren unbedingt das Häkchen bei **„Add python.exe to PATH“** setzen.
- **Visual Studio Code** mit der Erweiterung **„Python“** von Microsoft (links in der Seitenleiste auf *Erweiterungen* klicken, „Python“ suchen, installieren).

**Projektordner öffnen:** In VS Code *Datei → Ordner öffnen…* wählen und den Ordner mit `prompt_archiv.py` auswählen. Dann startet das Terminal automatisch im richtigen Ordner.

**Terminal öffnen:** *Ansicht → Terminal* (oder `Strg + Ö`). Unten öffnet sich eine PowerShell.

**Falls nötig, in den Projektordner wechseln:**

```powershell
cd "C:\Prompt Archiv"
```

> Tipp: `cd ` tippen, den Ordner aus dem Explorer ins Terminal ziehen und Enter drücken. Mit `dir prompt_archiv.py` prüfst du, ob du im richtigen Ordner bist.

**Optional – Paketmanager pip aktualisieren:**

```powershell
python -m pip install --upgrade pip
```

**Alle benötigten Pakete installieren:**

```powershell
python -m pip install customtkinter pillow fpdf2 pyinstaller
```

Das installiert `customtkinter` (Oberfläche), `pillow` (Bilder), `fpdf2` (PDF-Export) und `pyinstaller` (EXE-Erstellung).

> Alternativ geht auch `python -m pip install -r requirements.txt pyinstaller` – das installiert dieselben Pakete aus der Datei `requirements.txt`.

**Prüfen, ob alles installiert ist:**

```powershell
python -m pip list
```

In der Liste sollten `customtkinter`, `pillow`, `fpdf2` und `pyinstaller` auftauchen.

> **Fehler „python wurde nicht gefunden“?** Verwende stattdessen den Windows-Starter `py`, z. B. `py -m pip install customtkinter pillow fpdf2 pyinstaller`. Oder installiere Python neu und setze dabei das Häkchen bei „Add python.exe to PATH“. Danach VS Code neu starten.

**Programm direkt testen:**

```powershell
python prompt_archiv.py
```

Oder in VS Code `prompt_archiv.py` öffnen und oben rechts auf das ▶-Symbol (*Run Python File*) klicken.

---

## 2. Eigenes Logo einbinden

Das Programm sucht beim Start nach einer Datei namens `logo.png`, `logo.jpg` oder `logo.jpeg`. Ist keine vorhanden, startet es einfach ohne Logo.

### Variante 1: Logo in den Ordner legen (ohne Neu-Build)

1. Kopiere deine Logo-Datei in den Programmordner (neben `prompt_archiv.py` bzw. die `.exe`).
2. Benenne sie exakt in `logo.png` (bei PNG) oder `logo.jpg` (bei JPG) um.
3. Starte das Programm neu.

**Prüfung:** Das kleine Logo erscheint oben neben „PROMPT ARCHIV | Alpha 2“, das große Logo mittig im Home-Tab.

### Variante 2: Logo fest in die .exe einpacken

So muss keine separate Bilddatei mehr neben der `.exe` liegen:

1. Lege `logo.png` (bzw. `logo.jpg`) vorübergehend in den Projektordner.
2. Führe im Terminal den Build mit `--add-data` aus (bei JPG den Dateinamen anpassen):

```powershell
python -m PyInstaller --noconsole --onefile --collect-all customtkinter --add-data "logo.png;." prompt_archiv.py
```

**Prüfung:** Der Build endet mit `completed successfully`. Danach wird das Logo angezeigt – auch wenn `logo.png` aus dem Ordner entfernt wird.

---

## 3. EXE erstellen

**Standard-Build (ohne eingebettetes Logo):**

```powershell
python -m PyInstaller --noconsole --onefile --collect-all customtkinter prompt_archiv.py
```

**Mit fest eingebettetem Logo:** siehe Variante 2 oben.

Nach dem Build:

1. Öffne den neuen Unterordner `dist`.
2. Verschiebe die fertige `prompt_archiv.exe` in deinen Programmordner (dorthin, wo auch `prompt_archiv.db`, `Archiv_Bilder` und `LoRA_Alben` liegen bzw. entstehen sollen).
3. Die Hilfsordner `build`, `dist` und die Datei `prompt_archiv.spec` kannst du danach löschen.

> Die `.exe` speichert Datenbank und Bilder immer in dem Ordner, in dem sie liegt.

### Die PyInstaller-Parameter erklärt

| Parameter | Bedeutung |
|---|---|
| `--noconsole` | Unterdrückt das schwarze Konsolenfenster im Hintergrund. |
| `--onefile` | Packt die gesamte Anwendung in eine einzige `.exe`. |
| `--collect-all customtkinter` | Bindet die Design-Dateien von CustomTkinter ein, damit die `.exe` beim Start nicht abstürzt. |
| `--add-data "logo.png;."` | Packt die Logo-Datei direkt mit in die `.exe`. |

---

## 4. Technischer Überblick (Alpha 2)

- **Portable relative Pfade:** Bilder werden relativ gespeichert (`Archiv_Bilder\...` bzw. `LoRA_Alben\...`). Beim Start wandelt `migrate_to_relative_paths()` alte feste Laufwerkspfade (z. B. `L:\` oder `I:\`) automatisch um – der Ordner lässt sich also verschieben oder auf einen anderen PC kopieren.
- **Sauberes Löschen:** Beim Entfernen von Einträgen (Massenlöschung, Detailfenster, Duplikat-Scanner) werden auch die zugehörigen Bilddateien gelöscht.
- **Geringer RAM-Verbrauch:** Galerie- und Vorschaubilder werden über `load_thumbnail()` direkt verkleinert geladen, Dateihandles sofort geschlossen.
- **Robuster PDF-Export:** Unter Windows wird Arial mit Unicode-Unterstützung genutzt; falls nicht verfügbar, werden Sonderzeichen automatisch bereinigt.
- **Metadaten-Erkennung:** Prompts werden automatisch aus Bildern von Fooocus, Automatic1111/Forge und ComfyUI gelesen.
- **Duplikat-Scanner im Hintergrund:** Die Ähnlichkeitssuche läuft in einem eigenen Thread, die Oberfläche friert nicht ein.
- **Weitere Fixes:** kollisionsfreie IDs beim LoRA-Massenimport, korrekte numerische Sortierung (`CAST(id AS INTEGER)`), saubere ZIP-Pfade und ein Fehlerprotokoll in `app.log`.

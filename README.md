# PictureComparer_v1
Looks for doubled images in Folder (21.12.2026)

## Bild-Duplikat-Finder (Windows 11, 64-bit)

Windows-Anwendung mit grafischer Oberfläche, um Bilder in einem Ordner auf
Duplikate zu prüfen und die Duplikate in einen frei wählbaren Zielordner zu
verschieben.

### Funktionen

- **Ordnerauswahl** für den Bildordner und separat für den Zielordner der Duplikate
- **Drei Vergleichsmethoden:**
  | Methode | Findet | Bemerkung |
  |---|---|---|
  | Exakt (SHA-256 über die Datei) | byte-identische Kopien | sehr schnell, Bilder werden nicht dekodiert |
  | Pixelgenau (SHA-256 über die Bilddaten) | identische Pixel, auch bei anderen Metadaten/Dateinamen | dekodiert jedes Bild |
  | Ähnliche Bilder (pHash, 256 Bit) | auch skalierte, neu komprimierte oder leicht veränderte Kopien | Schwellwert einstellbar |
- **Unterordner** optional mit einbeziehen
- **Ergebnisliste nach Gruppen** mit Dateigröße, Auflösung und Abweichung,
  **Bildvorschau** per Klick auf einen Eintrag
- **Automatische Auswahl:** pro Gruppe bleibt das Bild mit der höchsten Auflösung
  (bei Gleichstand die größte Datei) als Original erhalten, alle anderen sind
  vorausgewählt. Die Auswahl ist pro Eintrag über die Checkbox änderbar.
- **Verschieben** in den Zielordner, optional mit beibehaltener Ordnerstruktur.
  Namenskonflikte werden automatisch mit `_dup1`, `_dup2` … gelöst, es wird
  nichts überschrieben und nichts gelöscht.
- Defekte oder nicht lesbare Dateien werden übersprungen und am Ende gemeldet.

### Verwendung

1. `BildDuplikatFinder.exe` starten (Build siehe unten).
2. **Bildordner** und **Zielordner** wählen.
3. Vergleichsmethode wählen (für die klassische Duplikatsuche: *Ähnliche Bilder*),
   bei pHash den Schwellwert einstellen und auf **Suchen** klicken.
4. Auswahl prüfen (Vorschau per Klick), ggf. Checkboxen anpassen.
5. **Ausgewählte verschieben …** klicken und bestätigen.

**Schwellwert (pHash, 0–40):** Die Hashes haben 256 Bit. `0` findet nur
praktisch identische Bilder, `6` ist ein guter Standard, Werte ab `10` sind
großzügiger und gruppieren auch stärker veränderte Bilder – dann bitte die
Vorschau zur Kontrolle nutzen. Der Zielordner darf nicht innerhalb des
Bildordners liegen.

### EXE unter Windows bauen

Voraussetzung: [Python 3.12 (64-bit)](https://www.python.org/downloads/windows/)
installiert, bei der Installation „Add python.exe to PATH" aktivieren.

```bat
build.bat
```

Das Skript installiert die Abhängigkeiten und PyInstaller und erzeugt
`dist\BildDuplikatFinder.exe` (eine einzelne Datei, ohne Konsolenfenster).
Alternativ baut der GitHub-Actions-Workflow (`.github/workflows/build.yml`)
bei jedem Push und Pull Request die EXE auf einem Windows-Runner und legt sie
als Artefakt `BildDuplikatFinder-Windows-x64` ab.

Manuell entspricht das:

```bat
py -m pip install -r requirements.txt pyinstaller
py -m PyInstaller --noconfirm --clean --onefile --windowed --name BildDuplikatFinder --collect-submodules dupfinder main.py
```

### Aus dem Quellcode starten

```bat
py -m pip install -r requirements.txt
py main.py
```

### Tests

```bat
py -m unittest discover -s tests -v
```

Die Tests erzeugen eigene Testbilder (identische Kopien, metadaten-veränderte,
stark komprimierte, verkleinerte und fremde Bilder) und prüfen alle drei
Suchmodi sowie das Verschieben inklusive Namenskonflikten.

### Warum ohne GPU-Beschleunigung?

Die Erkennung läuft bewusst auf der CPU (gilt auch für AMD-GPUs): Vor jedem
Pixelvergleich müsste das Bild dekodiert und in den GPU-Speicher übertragen
werden – dieser Aufwand ist bei Duplikatsuchen typischerweise größer als der
eigentliche Vergleich. Die Hash-Verfahren (SHA-256, pHash mit 256 Bit und
vektorisierten paarweisen Vergleichen via NumPy) sind um Größenordnungen
weniger rechenintensiv als ein Pixel-für-Pixel-Vergleich. Eine optionale
GPU-Beschleunigung (DirectML/OpenCL) ließe sich bei Bedarf nachrüsten.

### Projektstruktur

```
main.py                 Startpunkt (auch für PyInstaller)
dupfinder/hashing.py    SHA-256-, Pixel- und pHash-Berechnung, Hamming-Distanz
dupfinder/scanner.py    Ordner scannen, Gruppen bilden, Dateien verschieben
dupfinder/gui.py        tkinter-Oberfläche
tests/test_dupfinder.py Tests der Such- und Verschiebelogik
build.bat               Baut die Windows-EXE lokal
.github/workflows/      Baut die EXE in GitHub Actions
```

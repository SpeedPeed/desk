# desk – Claude bedient deinen Windows-PC

`desk` ist ein kleines MCP-Tool, mit dem Claude Programme auf deinem PC bedient: klicken, tippen, Tastenkürzel, Fenster lesen.
Es liest Fenster als kurze Textliste statt über Screenshots und spart so viele Tokens.
Getestet unter Windows 11 mit Notepad, Paint, Explorer, Rechner, Einstellungen, Edge, Teams, Word, VS Code und Autodesk Inventor.

**Solange Claude den PC bedient, pulsiert der Bildschirmrand blau. Dann bitte nicht tippen oder klicken.**

## Einrichtung

1. Entpacke den Ordner nach `C:\Users\<dein Name>\desk`.
2. Öffne die Claude-Desktop-App, Bereich **Code**, und wähle diesen Ordner aus.
3. Kopiere den Prompt unten hinein und lass Claude die Einrichtung machen.
4. Beende Claude danach komplett: Rechtsklick auf das Claude-Symbol unten rechts in der Taskleiste → „Beenden“. Dann neu starten.
5. Probiere in einer neuen Sitzung: *„Öffne den Rechner und rechne 7 × 6.“*

## Prompt für die Einrichtung

```
Richte das MCP-Tool "desk" aus diesem Ordner auf meinem Windows-PC ein.

1. Lies zuerst desk.py und requirements.txt komplett durch. Erkläre mir in 3–4 Sätzen,
   was das Tool tut und ob dir etwas verdächtig vorkommt. Mach erst danach weiter.
2. Prüfe, ob Python 3.11 oder neuer installiert ist. Falls nicht, sag mir, wie ich es installiere
   (python.org oder Microsoft Store), und warte auf mich.
3. Installiere die Pakete: python -m pip install -r requirements.txt
   Prüfe dann mit `python -m py_compile desk.py`, dass alles passt.
4. Trage den Server in Claude Code für alle Sitzungen ein (User-Scope). Nimm dafür
   `claude mcp add --scope user desk -- python "<voller Pfad>\desk.py"`, falls der claude-Befehl
   existiert. Sonst trage ihn in ~/.claude.json unter "mcpServers" ein:
   {"type": "stdio", "command": "<voller Pfad zu python.exe>", "args": ["<voller Pfad>\\desk.py"]}
   Mach vorher eine Sicherungskopie jeder Datei, die du änderst.
5. Füge in ~/.claude/settings.json einen Stop-Hook hinzu, der beim Ende jeder Antwort den blauen
   Rahmen ausschaltet. Der Befehl lautet `python "<voller Pfad>/desk.py" --release`.
   Vorhandene Einstellungen und Hooks bleiben erhalten.
6. Optional, damit es auch in normalen Chats und Projekten geht: Suche claude_desktop_config.json.
   Sie liegt unter %APPDATA%\Claude\ oder bei der Store-Version unter %LOCALAPPDATA%\Claude-Data\<Ordner>\.
   Nimm die Datei, die bereits Einstellungen enthält. Trage dort unter "mcpServers" ein:
   "desk": {"command": "<voller Pfad zu pythonw.exe>", "args": ["<voller Pfad>\\desk.py"]}
   Sicherung vorher, alle anderen Einträge unverändert lassen.
7. Optional, für einen unsichtbaren Zusatzbildschirm (siehe unten): Frag mich zuerst, ob ich ihn will.
   Nur wenn ja: Installiere den Virtual Display Driver mit
   `winget install VirtualDrivers.Virtual-Display-Driver` (braucht Administratorrechte, ich bestätige das).
   Prüfe danach mit `python vscreen.py status`, dass er gefunden wird. Teste `python vscreen.py on`
   und schalte ihn mit `python vscreen.py off` wieder aus.
8. Sag mir zum Schluss, welche Dateien du geändert hast und wo die Sicherungen liegen.
   Erinnere mich daran, Claude komplett zu beenden und neu zu starten.
```

## Optional: Unsichtbarer Zusatzbildschirm

Mit dem kostenlosen **Virtual Display Driver** bekommt Windows einen zusätzlichen Bildschirm, den du nicht siehst.
Claude kann dort Programme öffnen und bedienen, während du auf deinem Bildschirm weiterarbeitest.

- Einrichtung: Schritt 7 im Prompt oben, oder selbst mit `winget install VirtualDrivers.Virtual-Display-Driver`.
  Die Einstellungen liegen danach unter `C:\VirtualDisplayDriver\vdd_settings.xml`.
- Benutzen: Sag z. B. *„Öffne Notepad auf dem virtuellen Bildschirm und schreib …“*. Claude schaltet ihn dann
  selbst ein. Von Hand geht es mit `python vscreen.py on`, `off` oder `status`.
- Der Bildschirm liegt schräg links oberhalb deines Hauptbildschirms und berührt ihn nur an einer Ecke.
  So rutscht deine Maus praktisch nie hinüber.
- Maus und Tastatur gibt es trotzdem nur einmal. Claude wartet daher, bis du kurz nichts tust, und bricht ab, wenn du eingreifst.
- Ohne den Treiber funktioniert alles andere ganz normal, nur der Zusatzbildschirm fehlt.

## So benutzt du es

- Sag Claude einfach, was es tun soll, z. B. *„Öffne Word und schreib einen Brief an …“* oder *„Mach in Inventor ein neues Bauteil mit einem Quader 20 × 10 × 5 mm“*.
- Der blaue Rand heißt: Claude arbeitet. Er geht aus, wenn Claude fertig ist, spätestens 3 Minuten nach der letzten Aktion.
- Claude tippt nie ins eigene Claude-Fenster. Tastatureingaben gehen nur an das Fenster, das Claude gerade bedient.

## Grenzen

- Programme, die als Administrator laufen, kann Claude nicht bedienen. Windows sperrt das.
- CAD-Zeichenflächen, der Text in Word und VS Code sowie Terminal-Ausgaben sind nur per Screenshot sichtbar.
- Inventor reagiert beim Auslesen langsam (1–19 s pro Abfrage).
- Wenn Claude Text eingibt, geht das über die Zwischenablage. Danach wird Text wiederhergestellt, Bilder oder Dateien in der Zwischenablage gehen verloren.
- Das Tool hat Zugriff auf alles, was am Bildschirm sichtbar ist. Gib Claude deshalb nur Aufgaben, die du auch selbst am PC erledigen würdest.

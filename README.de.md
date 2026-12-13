# CS:S Map Manager 1.1

Eine lokale Windows-App zum Finden, Installieren und Starten von Counter-Strike: Source-Maps von GameBanana.

## Loslegen

1. Öffne **CSS-Map-Manager.exe** unter Windows 10/11 x64. Für die portable EXE ist keine Python-Installation nötig. Die EXE ist nicht digital signiert.
2. Die App sucht automatisch nach deiner Steam-Installation und deren Bibliotheken. Falls nötig, wähle über **Ordner wählen …** den Ordner `Counter-Strike Source` oder direkt `cstrike`.
3. **GameBanana** öffnet den Katalog mit den ältesten Einträgen zuerst. Wähle eine Kategorie oder suche zum Beispiel nach `rats`, `dolls` oder `westwood`. Mit **Anwenden** oder Enter lädst du die Ergebnisse. Mit den Pfeilen neben dem Screenshot blätterst du durch die Bilder.
4. Wähle bei mehreren Dateien das gewünschte Paket und klicke **Download & installieren**. Danach findest du die BSP im Reiter **Installierte Maps**. **Map über Steam starten** übergibt `-applaunch 240 +map MAPNAME`. Beende ein bereits laufendes CS:S vor einem neuen Start über die App.

Die Stichwortsuche folgt der Relevanz von GameBanana. Kategorie und Jahr können Suchseiten ausdünnen, daher kann eine leere Seite trotzdem einen aktiven **Weiter**-Knopf haben. Ohne Suchbegriff werden Kategorie und Sortierung direkt an GameBanana übergeben. Das Jahr bezieht sich auf das Veröffentlichungsdatum auf GameBanana.

**Rangliste** sortiert nach Downloads oder Likes über alle Maps der ausgewählten Kategorie. Der Jahresfilter kann einzelne Ränge ausblenden. Die Tabelle zeigt Downloads und Likes. Die Map-Details zeigen zusätzlich die Aufrufe, wenn GameBanana einen Wert liefert. Ein Strich steht für einen fehlenden Wert.

Über **☆ Favorit speichern** legst du dir eine lokale Merkliste an. Unter **Favoriten** kannst du sie filtern, gespeicherte Maps öffnen und Einträge entfernen. Die Merkliste mit den beim Speichern bekannten Kennzahlen findest du unter `%LOCALAPPDATA%\CSS Map Manager\favorites.json`. Sie bleibt beim Austausch der EXE erhalten und ist ohne Konto oder Internet einsehbar. Screenshots und Installation von Online-Maps brauchen weiterhin eine Verbindung.

Ein über den Browser heruntergeladenes Paket kannst du im Reiter **Installierte Maps** über **Lokales Archiv installieren …** importieren. Für RAR verwendet die App vorhandenes UnRAR, 7-Zip oder Windows-`tar.exe`. Für bestimmte RAR-Varianten, etwa manche Solid-Archive, brauchst du [7-Zip](https://www.7-zip.org/) oder WinRAR. Dateien in den stock VPKs oder in `cstrike/custom` sind nicht Teil der Liste. Sie zeigt lose BSPs direkt aus `cstrike/maps`.

## Installation und Dateikonflikte

- Unterstützt ZIP, RAR, 7z und einzelne Source-BSPs. GameBanana-Dateigröße und MD5 werden geprüft, sofern die API sie liefert. Downloads erfolgen per HTTPS mit kontrollierten Weiterleitungen.
- Die App liest die einzelnen Archivmitglieder in einem temporären Bereich. Absolute Pfade, Traversal, Windows-Gerätenamen, alternative Datenströme, Links und doppelte Pfade brechen die Installation ab. Größenlimits liegen bei 768 MiB für Download und Einzeldatei sowie 2 GiB angekündigtem Gesamtinhalt.
- Nur benötigte lose Ressourcentypen gelangen nach `maps`, `materials`, `sound` und `models`. Die App kopiert keine losen Programme, Skripte, CFGs, Plugins oder verschachtelten Archive. BSPs werden anhand der Source-Kennung geprüft. Das ersetzt keine Prüfung der Spieldaten oder der in BSPs eingebetteten Inhalte.
- Identische Zieldateien werden übersprungen. Sobald eine vorhandene Datei abweicht, bricht das ganze Paket vor dem Kopieren ab. Bei einem Schreibfehler versucht die App, alle durch diesen Versuch neu geschriebenen Dateien zurückzunehmen und meldet verbleibende Dateien. Temporäre Downloads werden nach Abschluss entfernt.
- Falls ein Paket besondere Installationsschritte oder weitere Mods voraussetzt, findest du die Hinweise über **Auf GameBanana**.

## Aus dem Quellcode starten und bauen

1. Entpacke das Quellcode-ZIP vollständig. Installiere [Python 3.13 für Windows](https://www.python.org/downloads/windows/) mit Python Launcher und Tcl/Tk.
2. Öffne **Start.cmd**. Beim ersten Start richtet das Skript eine lokale Python-Umgebung ein und lädt die Abhängigkeiten.
3. Für eine eigene Windows-x64-EXE öffne **Build.cmd**. PyInstaller schreibt `dist\CSS-Map-Manager.exe`. Die EXE lässt sich einzeln kopieren.

Tests nach der Einrichtung aus dem Quellordner starten:

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

## GameBanana

Die App verwendet die öffentlich erreichbaren v11-Endpunkte. Die Antworten wurden am 29.11.2026 direkt geprüft.

- [Mod/Index – CS:S-Kategorie Maps, älteste zuerst](https://gamebanana.com/apiv11/Mod/Index?_aFilters%5BGeneric_Game%5D=2&_aFilters%5BGeneric_Category%5D=5535&_sSort=Generic_Oldest&_nPerpage=3)
- [ModCategory/5535/SubCategories](https://gamebanana.com/apiv11/ModCategory/5535/SubCategories)
- [Util/Search/Results – Beispielsuche „rats“](https://gamebanana.com/apiv11/Util/Search/Results?_sSearchString=rats&_idGameRow=2&_sModelName=Mod&_nPage=1)
- [Mod/103652/ProfilePage – Dateiliste und Screenshot-Metadaten](https://gamebanana.com/apiv11/Mod/103652/ProfilePage)
- [Core/Item/Data – dokumentierte Sammelabfrage für Download- und Like-Zähler](https://api.gamebanana.com/docs/endpoints/Core/Item/Data)

Der Dateidownload folgt dem Link aus `_aFiles[]._sDownloadUrl`. Beispielsweise leitete `https://gamebanana.com/dl/343377` zum offiziellen Datei-CDN weiter. Screenshots kommen von `images.gamebanana.com`. Die App startet höchstens eine HTTP-Anfrage pro Sekunde, lädt die Zähler gesammelt pro besuchter Ergebnisseite und ruft Details und Bilder nur für die ausgewählte Map ab. Sie puffert kürzlich geladene Antworten und respektiert `Retry-After` bei Drosselung. Bei HTTP 429 ohne Zeitangabe wartet sie lokal mindestens 60 Sekunden bis zur nächsten Anfrage. Das Tempo ist ein Limit der App.

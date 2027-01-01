# ADR 0107: Lokale Ausweisprüfung über die MRZ

## Problem

Antragstellende laden oft Fotos ihres Ausweises oder Passes als Nachweis hoch. Teils weicht die
Staatsangehörigkeit auf dem Dokument von der im Antrag angegebenen ab. Die Tafel möchte das beim
Bearbeiten und bei der Aufnahme leicht erkennen können. Ausweisbilder und Nationalität sind
besonders sensible Daten – sie dürfen nicht ungefragt an einen externen Dienst (KI, OCR-Cloud)
gesendet werden, und die Prüfung darf nicht automatisch über Menschen entscheiden.

## Entscheidung

bintafeln liest die **maschinenlesbare Zone (MRZ)** eines Ausweis-Fotos **lokal auf dem Server**
und zeigt das Ergebnis als Hinweis. Kein externer Dienst, keine KI – das Bild verlässt den Server
nicht.

- Erkennung in zwei Stufen (Logik in `apps/antraege/ausweis_pruefung.py`):
  1. **PassportEye** (bevorzugt) findet die MRZ-Zone selbst im Foto, schneidet nur dieses Band aus,
     vergrößert es und liest es mit **Tesseract**; die zeichenweise Auswertung kennt die festen
     Positionen der MRZ und korrigiert typische OCR-Verwechslungen (O/0, B/8).
  2. **Tesseract über das ganze Bild** + Paket **mrz** als Rückfall, falls kein Band gefunden wird.
  Beide nutzen Tesseract (im App-Image, Dockerfile) und werten nach ICAO 9303 mit Prüfziffern aus.
- **PDF-Nachweise werden einbezogen** (`apps/antraege/pdf_bilder.py`, PDFium über `pypdfium2`): Viele
  laden ihren Ausweis als PDF hoch (oft mit sehr guten Scans). Für die Prüfung werden die ersten
  Seiten lokal in Bilder gerendert und wie Fotos behandelt (`ausweis_pruefung.pruefen_datei`). In
  der Oberfläche zeigt die Nachweis-Kachel eines PDFs eine kleine Vorschau der ersten Seite
  (`nachweis_vorschau`, lokal gerendert, nicht serverseitig zwischengespeichert, da der Nachweis
  verschlüsselt liegt); ein Klick öffnet weiterhin das vollständige PDF.
- Die MRZ liefert Dokumentart, ausstellendes Land und Staatsangehörigkeit als ISO-Code; über die
  vorhandene Länderliste (`apps/core/auswahl.STAATEN`, alpha-2 → alpha-3 im Modul) wird der
  deutsche Name gezeigt und mit der Angabe im Antrag verglichen.
- **Zuschaltbar**, standardmäßig aus (`AntragEinstellungen.ausweis_pruefen`); ein Knopf
  „Ausweis prüfen" je Nachweis-**Foto** auf der Antragsseite und im Aufnahme-Assistenten (Recht
  `antraege.sehen`). Jeder Aufruf wird protokolliert (wie das Ansehen eines Nachweises).
- **Automatischer Abgleich über alle Nachweise** (`apps/antraege/ausweis_scan.py`): Ein Antrag wird
  über **alle** Bild-Nachweise geprüft; eine **Abweichung** liegt nur vor, wenn die erkannte
  Staatsangehörigkeit zu **keiner** angegebenen passt (Hauptperson + Angehörige). Das Ergebnis steht
  am Antrag (`ausweis_staat`, `ausweis_abweichung`, `ausweis_anhang`, `ausweis_geprueft_am`). **Neue
  Anträge** werden beim Eingang automatisch geprüft (ein Daemon-Thread, der seine DB-Verbindung
  selbst schließt – kein Celery, passend zu den gunicorn-Prozessen); über die Antragsliste lassen
  sich auf Befehl **alle** Anträge prüfen (ebenfalls im Hintergrund, Fortschritt im gemeinsamen
  Datenbank-Cache, ADR 0093). Die Sammelprüfung arbeitet nur noch **noch nicht geprüfte** Anträge
  (ohne `ausweis_geprueft_am`) ab und ist damit **fortsetzbar**: Beendet ein App-Neustart (z. B.
  ein Update) den Hintergrund-Thread, bleibt der Fortschritt im Cache, der Lauf gilt ohne frisches
  Lebenszeichen (`aktualisiert`, Schwelle `VERWAIST_SEKUNDEN`) als **unterbrochen**, und der nächste
  Aufruf der Antragsliste bzw. das Fortschritt-Polling setzt ihn automatisch an der Abbruchstelle
  fort (`fortsetzen_wenn_unterbrochen()`). Ein verwaister Lauf blockiert den Start-Knopf nicht mehr.
  **Robust gegen einzelne kaputte Nachweise:** Die Sammelprüfung läuft in einem **eigenen Prozess**
  (Management-Befehl `ausweise_pruefen`, getrieben von `alle_pruefen_jetzt`), mit einem **Zeitlimit
  je Antrag** (`ZEIT_JE_ANTRAG`, SIGALRM). So hält ein Nachweis, der eine Bild-/PDF-Bibliothek zum
  **Absturz** (Segfault) bringt oder **endlos hängen** lässt – was Python im laufenden Prozess nicht
  abfangen kann – den Lauf nicht mehr an: Bei einem Hänger greift das Zeitlimit, bei einem Absturz
  erkennt der Treiber den fehlenden Fortschritt; der Antrag wird übersprungen (als geprüft markiert)
  und der Lauf läuft weiter. Zusätzlich meldet `apps.core.privatdateien.lesen()` eine nicht lesbare
  Datei als `None` (statt zu werfen), wie sein Docstring zusagt. Lässt sich der Unterprozess nicht
  starten, rechnet der Treiber im selben Prozess weiter (dann ohne Absturz-/Hänger-Schutz).
  Gefunden wird nur ein **Hinweis**: in der Liste ein Marker „Ausweis ≠"
  neben der Nummer, auf der Antragsseite ein Banner **mit Bild** und – mit `antraege.bearbeiten` –
  die Übernahme der erkannten Staatsangehörigkeit in den Antrag. Wird kein Ausweis gefunden oder
  passt alles, gibt es **keinen** Hinweis. Es wird nie etwas automatisch geändert.
- **Ehrlich bei Unsicherheit:** Fehlt die MRZ oder ist sie unleserlich, meldet bintafeln „kein
  maschinenlesbarer Ausweis erkannt" und rät nichts. Das Ergebnis ist nur ein Hinweis; die
  Entscheidung trifft ein Mensch.
- **Darstellung:** Das Ergebnis erscheint in voller Breite unter den Nachweis-Kacheln (nicht im
  schmalen Vorschaukästchen). Im Mittelpunkt steht die erkannte **Staatsangehörigkeit**; weicht sie
  von der Antragsangabe ab, kommt ein deutlicher Hinweis. Wer bearbeiten darf, kann die
  Staatsangehörigkeit im Antrag über ein Auswahlmenü direkt überschreiben
  (`nachweis_staat_uebernehmen`, Recht `antraege.bearbeiten`).

- **Sammel-Prüfseite** (`antraege:ausweis_pruefung_liste`, Recht `antraege.bearbeiten`): Nach einem
  großen Lauf müssen Abweichungen nicht mehr Antrag für Antrag geöffnet werden. Eine eigene Seite
  listet alle offenen Abweichungen (`ausweis_abweichung=True`, noch nicht erledigt) mit kleiner
  Vorschau des beim Scan gewählten Nachweises (`ausweis_miniatur`, lokal gerendert – Bild verkleinert
  oder erste PDF-Seite, nichts zwischengespeichert), der angegebenen und der erkannten
  Staatsangehörigkeit und je Zeile drei Aktionen (`ausweis_entscheiden`): **Übernehmen** (erkannten
  Staat in den Antrag schreiben, wie das Auswahlmenü auf der Antragsseite), **Nicht übernehmen**
  (Antrag bleibt, Hinweis erledigt) und **Ansehen** (Antrag in neuem Tab). Eine abgeschlossene
  Abweichung merkt sich das neue, abgeleitete Feld `Antrag.ausweis_erledigt`; sie verschwindet sofort
  aus der Liste und aus dem Menü-Zähler. Weiterhin nur ein Hinweis, die Entscheidung trifft ein
  Mensch.

## Begründung

Die MRZ ist standardisiert und mit Prüfziffern gesichert, daher lokal zuverlässig lesbar, wo sie
klar fotografiert ist. Lokal statt Cloud/KI schützt die sensiblen Daten (Datenschutz als
Fundament) und spart eine Rechtsgrundlage für die Übermittlung.

Die erste, leichte Variante (Tesseract über das ganze Bild + mrz) scheiterte in der Praxis an
echten Handy-Fotos: Tesseract fand die MRZ-Zeilen neben Gesicht, Rand und Muster meist gar nicht,
und selbst bei sauberen Bildern verwechselte es O/0, sodass die Prüfziffern scheiterten. Darum
liest jetzt **PassportEye** zuerst: Es grenzt die MRZ-Zone im Bild ein und liest nur dieses Band –
der entscheidende Schritt, der auf realen Fotos erst Treffer bringt. Das zieht als feste
Abhängigkeiten scikit-image/scipy/numpy u. a. nach (bewusst die „größere" Variante, da
Zuverlässigkeit hier wichtiger ist als ein schlankes Image); alle permissiv lizenziert (MIT/BSD),
AGPL-verträglich. Der bisherige Weg bleibt als Rückfall erhalten.

## Nachtrag: Staatsangehörigkeit aus dem Textfeld, wenn keine MRZ (Stufe 3)

Die MRZ steht nur auf **einer** Seite des Ausweises. Lädt jemand nur die andere Seite hoch, fanden
Stufe 1 (PassportEye) und Stufe 2 (ganzes Bild) nichts. Als **dritte Stufe** liest `_staat_aus_text`
den freien OCR-Text (deutsch+englisch) und sucht die Beschriftung
**„Staatsangehörigkeit / Nationality"**; im Ausschnitt dahinter (Zeile + zwei Folgezeilen) erkennt
`_code_aus_fenster` einen **alpha-3-Ländercode** (z. B. `SYR`), einen **deutschen Ländernamen** oder
das Adjektiv **„deutsch"** und macht daraus einen Code. Gewertet wird nur, was zu einem **gültigen
Land** (`ALPHA3_NAME`/`STAATEN`) gehört; Alltagswörter wie „and"/„are" (Andorra/VAE) sind gesperrt,
um Fehltreffer zu vermeiden.

Der so gewonnene Befund ist bewusst als **schwächerer Hinweis** markiert (`nur_feld=True`, keine
Prüfziffern geprüft) und im Ergebnis entsprechend gekennzeichnet. Das hebt die Trefferquote
deutlich, ohne je etwas automatisch zu entscheiden – die MRZ-Prüfung bleibt die erste Wahl.

## Nachtrag: „Alle neu prüfen“ (rückwirkend)

Ein normaler Lauf prüft nur noch nicht geprüfte Anträge (fortsetzbar). Mit **„Alle neu prüfen“**
(`ausweis_scan.alle_neu_pruefen_starten`) setzt bintafeln die Einordnung aller noch nicht
**erledigten** Anträge zurück (`ausweis_geprueft_am`/`ausweis_befund` leer) und liest sie neu, sodass
eine verbesserte Erkennung (z. B. Bescheid-Stichwörter, Staatsangehörigkeits-Feld) nachträglich
greift. Von Hand erledigte Fälle bleiben unberührt.

## Nachtrag: Bereich aufs Bild ziehen (gezielt lesen)

Bei klar lesbaren Ausweisen liest die MRZ-Automatik gelegentlich Müll (kein echtes Land); solche
Lesungen werten wir nicht mehr als Abweichung (sie landen bei „unklar“). Zusätzlich kann ein Mensch
im großen Bild-Popup der Prüfungsseite ein **Rechteck** über die Staatsangehörigkeit ziehen:
`land_aus_ausschnitt` schneidet nur diesen Ausschnitt aus (PDF: erste Seite), liest ihn per OCR und
sucht darin mit `_code_aus_fenster` ein **gültiges** Land (alpha-3-Code, deutscher Ländername oder
„deutsch“). Das Ergebnis wird vorgeschlagen und lässt sich mit einem Klick in den Antrag übernehmen
(`ausweis_bereich_lesen` → `nachweis_staat_uebernehmen`). Das Zeichnen funktioniert mit Maus und
Touch (Pointer-Events), für die klar lesbaren Fälle, an denen die Voll-Automatik scheitert.

## Nachtrag: Übernehmen gilt als „erledigt“ (Entscheidung bleibt)

Das Übernehmen der Staatsangehörigkeit **auf der Antragsseite** bzw. im Bild-Popup
(`nachweis_staat_uebernehmen`) setzt jetzt – wie die Sammel-Prüfungsseite (`ausweis_entscheiden`) –
auch `ausweis_erledigt=True`. So merkt sich bintafeln die Entscheidung einheitlich: Der Fall bleibt
bei einem späteren **„Alle neu prüfen“** unberührt und taucht nicht erneut als Abweichung auf (z. B.
weil die Automatik beim erneuten Lesen wieder eine – womöglich falsche – Nationalität meldet). Am
Antrag selbst wird nur die vom Menschen gesetzte Staatsangehörigkeit gespeichert.

## Nachtrag: „Neu prüfen“ je Ausweis (Vorschau-Popup)

Im großen Bild-Popup der Sammel-Prüfungsseite gibt es neben „Ist ein Bescheid“ und „Nationalität
im Bild lesen“ den Knopf **„🔄 Neu prüfen“** (`ausweis_neu_pruefen_einzeln`). Er liest **genau diesen
einen Antrag** noch einmal über die volle Automatik (`ausweis_scan.antrag_pruefen`) und speichert das
Ergebnis; die Seite lädt danach neu, sodass die Zeile das neue Ergebnis zeigt. So kann man einen
einzelnen Fall gezielt erneut lesen lassen – etwa nachdem die Erkennung verbessert wurde –, ohne den
ganzen Bestand über „Alle neu prüfen“ laufen zu lassen.

## Nachtrag: Vorschau-Popup überall gleich, Land von Hand wählbar

Das große Vorschau-Popup bietet seine Prüf-Knöpfe (Bescheid einordnen, Bereich lesen, übernehmen)
jetzt auch **auf der Antragsseite** (Kacheln in `_nachweis_kacheln.html`), nicht nur auf der
Sammel-Prüfungsseite – die Vorlagen tragen dafür dieselben `data-…-url`-Attribute. Zusätzlich hat
das Popup eine **Länder-Auswahl**, mit der sich die Staatsangehörigkeit **von Hand** setzen lässt
(nicht nur über die Bild-Erkennung): die Optionen werden einmal aus einer Seitenvorlage
`<template id="ausweis-staaten-optionen">` geklont (gefüllt aus `staaten` bzw. `ausweis_staaten`),
und eine Auswahl verhält sich wie ein erkanntes Land (Knopf „… übernehmen“ → `nachweis_staat_uebernehmen`).

## Nachtrag: Ländercode direkt an Ziffern (MRZ)

`_code_aus_fenster` erkennt einen Ländercode jetzt auch, wenn er – wie in der MRZ – direkt an
Ziffern klebt (z. B. „…662UKR100…“); die frühere Wortgrenze `\b` griff zwischen Ziffer und
Buchstabe nicht und übersah den Code. In echtem Text greift die Erkennung weiterhin nicht in
längere Wörter hinein. Zusätzlich liest `land_aus_ausschnitt` einen über die MRZ gezogenen
Ausschnitt notfalls mit der MRZ-Lesung (nur Großbuchstaben/Ziffern), wenn der normale OCR-Text
keinen Code ergibt.

## Nachtrag: nie eine ungültige Staatsangehörigkeit anzeigen

`pruefen()` gibt eine erkannte **Staatsangehörigkeit** und ein **ausstellendes Land** nur noch dann
aus, wenn der gelesene Code ein **echtes Land** aus der Länderliste ergibt (`_staat_name`). Früher
fiel die Anzeige auf die **Rohlesung** der MRZ zurück, sodass bei Fehllesungen Phantasie-„Staaten"
wie „E<E" im Ergebnis der manuellen „Ausweis prüfen"-Schaltfläche standen. Jetzt bleibt das Feld in
so einem Fall **leer**; das Ergebnis sagt ehrlich „Staatsangehörigkeit nicht erkannt – bitte von
Hand prüfen". Der Code (z. B. „UKR") wird nur zu einem gültigen Land gezeigt. Damit kann an keiner
Stelle mehr ein Land auftauchen, das es nicht gibt (die Sammel-Prüfung filterte schon über
`LAENDERCODE`; nun filtert die Quelle selbst).

## Nachtrag: verdrehte Ausweise und PDFs im Popup

Manche Ausweise werden um 90/180/270° **verdreht** übermittelt – die MRZ-/OCR-Lesung erwartet aber
aufrechten Text. Scheitert die Lesung aufrecht, probiert bintafeln jetzt die drei gedrehten
Varianten: `_mrz_roh()` dreht das Bild (`_dreh_bytes`) und liest erneut; `land_aus_ausschnitt`
probiert den gezogenen Ausschnitt ebenfalls in allen vier Lagen. Die Drehung ist nur ein
Rückfall (kostet also nur, wenn aufrecht nichts gefunden wird).

**PDF-Nachweise im Popup:** Bild- **und PDF**-Nachweise öffnen jetzt im selben großen Vorschau-Popup
mit denselben Knöpfen; beim PDF wird die gerenderte erste Seite gezeigt (`data-vorschau` →
`nachweis_vorschau`), der Bereich-Lesen-Ausschnitt trifft dieselbe erste Seite (`land_aus_ausschnitt`,
PDF → erste Seite). „In neuem Fenster öffnen“ führt weiter zur vollständigen Datei. Vorher öffneten
PDFs in einem eigenen Fenster ohne die Prüf-Knöpfe.

## Nachtrag: mehrseitige PDFs durchsuchen

Ein mehrseitiges PDF (z. B. ein Bescheid, in dem auch die eingescannte Ausweiskontrolle steckt)
wird jetzt **Seite für Seite** nach einer MRZ durchsucht: `pdf_bilder.seiten_lazy` rendert die Seiten
als Generator (erst beim Durchlaufen), `pruefen_datei` bricht bei der ersten lesbaren Seite ab. So
kostet ein früh gefundener Ausweis wenig, und ein tiefer im Dokument liegender wird trotzdem noch
gefunden (Kappung bei 8 Seiten; der Hintergrundlauf hat ohnehin ein Zeitlimit je Antrag).

## Nachtrag: altes `pdfminer` entfernt

`pdfminer` (letzte Fassung von 2019) stand nur in `requirements.txt`, weil PassportEye 2.2 es
verlangte; `pycryptodome` kam als dessen Abhängigkeit mit. PassportEye 2.3 verlangt stattdessen den
gepflegten Nachfolger **`pdfminer.six`**. Nebeneinander installiert legen beide ihre Dateien in
denselben Ordner `pdfminer` und überschreiben sich, ohne dass `pip` das meldet. Deshalb sind jetzt
nur noch `pdfminer.six` und dessen Abhängigkeit `charset-normalizer` festgelegt. bintafeln selbst
benutzt keines davon (PDF-Seiten rendert PDFium). Auf 112 erfundenen Testbildern waren alle
Ergebnisse vorher und nachher gleich.

Mit der Umstellung auf `fastmrz` (nächster Nachtrag) sind PassportEye und damit auch `pdfminer.six`
entfallen.

## Nachtrag: `fastmrz` statt PassportEye

**Problem:** PassportEye verlor bei Karten mit drei Zeilen (Personalausweis, Aufenthaltstitel) oft
eine Zeile, brauchte für ein einzelnes großes Foto bis zu 1,3 GB Arbeitsspeicher und zog rund 18
weitere Pakete nach.

**Entscheidung:** Stufe 1 liest jetzt `fastmrz` (`_fastmrz()`): eigenes kleines Modell über OpenCV,
lokal auf dem Server, ohne Tesseract. Stufe 2 und 3 (Tesseract) bleiben.

- **Jede Seite nur einmal:** `fastmrz` findet gedrehte MRZ-Zeilen selbst (im Test 40 von 40 in jeder
  der drei Drehungen). Die drei zusätzlichen Durchgänge mit gedrehtem Bild entfallen in `_mrz_roh()`,
  auch für Tesseract; das spart bei langen PDFs ohne Ausweis die meiste Zeit. Beim von Hand gezogenen
  Ausschnitt (`land_aus_ausschnitt`) bleibt das Drehen.
- **Unsichere Treffer zählen nicht:** Auf Briefen „liest“ `fastmrz` gelegentlich eine MRZ, die keine
  ist. Gewertet wird nur, wenn alle Prüfziffern stimmen oder Dokumentart und Staatsangehörigkeit echt
  sind.
- **Befehl `test` entfernen:** Das Paket bringt (in 3.2.0) versehentlich einen Befehl `test` mit, der
  das `test` des Systems verdeckt. Das `Dockerfile` löscht ihn gleich nach der Installation.

**Begründung:** Eine Probe auf einer Installation mit 60 vorhandenen Nachweisen (nur Anzahlen):

| | PassportEye | fastmrz |
|---|---|---|
| Land erkannt, passt zum Antrag | 14 | 16 |
| Land erkannt, steht nicht im Antrag | 0 | 0 |
| abgebrochen: zu wenig Arbeitsspeicher | 2 | 0 |
| abgebrochen: länger als 90 Sekunden | 2 | 9 |

Keinen Treffer fand nur PassportEye, zwei fand nur `fastmrz`. In der Probe lief `fastmrz` noch mit
allen vier Drehungen. Für eine Textseite ohne Ausweis braucht es länger als PassportEye (im Test rund
2 statt 0,4 Sekunden), deshalb der eine Durchgang. Der ganze Ablauf ist damit trotzdem
schneller und sparsamer: ein erfundenes dreiseitiges PDF ohne Ausweis 18 statt 62 Sekunden und 256
statt 901 MB (vier Prozessorkerne). Auf erfundenen Bildern war der Abstand viel größer
(152 statt 88 von 152); für echte Fotos sagt das wenig, weil `fastmrz` selbst mit künstlichen Bildern
trainiert ist. Der Befehl für die Probe ist wieder entfernt.

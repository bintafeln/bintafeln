# ADR 0274: Nutzung von „Wartezeit aufs Handy“ und Kiosk zählen

## Problem

Die Tafel möchte wissen, wie oft die Seite „Wartezeit aufs Handy“ (ADR 0090) und der Scanner am
Kiosk tatsächlich genutzt werden. Bisher gibt es dazu nichts: Die Meldungen am Kiosk gelten nur für
den laufenden Tag, und je Handy ist nur vermerkt, wann es eingerichtet und zuletzt benutzt wurde.

## Entscheidung

- Ein Zähler je Tag und Ausgabestelle (`aufruf.Nutzungstag`): Haushalte mit der Seite auf dem
  Handy, neu eingerichtete Handys (getrennt nach Aushang und Ausweis), eingeschaltete
  Push-Nachrichten, Haushalte am Kiosk.
- Gezählt wird beim Geschehen selbst über `apps/aufruf/nutzung.py`. Ob ein Haushalt heute schon
  gezählt ist, sagen Angaben, die es ohnehin gibt: `HandyZugang.zuletzt_am` und die `KioskMeldung`
  des Tages. Es entsteht keine Liste, wer wann gescannt hat.
- Die Seite „Nutzung von Handy und Kiosk“ zeigt die Zahlen für einen Zeitraum, je Tag und je
  Ausgabestelle, daneben die Haushalte mit einer Abholung an dem Tag und den Anteil.
  Nachtrag: Verglichen wird nur mit Ausgabestellen, an denen Handy bzw. Kiosk im Zeitraum genutzt
  wurde, und dort erst ab dem ersten gezählten Tag (`nutzung.Abholende`) – nicht überall sind
  Handy und Kiosk in Betrieb, und gezählt wird erst seit Einführung der Seite.
- Eigenes Recht `aufruf.nutzung`, das keine mitgelieferte Rolle bekommt – zunächst sieht die Seite
  nur der Admin.

## Begründung

Zahlen je Tag genügen für die Frage, ob sich Aushang, Ausweis-Code und Kiosk lohnen, und sie
enthalten keine Personendaten. Deshalb haben sie auch keine Löschfrist. Zurückliegende Tage lassen
sich nicht nachtragen, weil dazu nichts gespeichert war.

# ADR 0277: Gesendete Mails beim Anbieter unter „Gesendet“ ablegen

## Problem

bintafeln verschickt Mails über SMTP. Die meisten Mail-Anbieter legen so verschickte Mails nicht
im Postfach ab, nur wenige tun es von selbst. Im Postfach der Tafel fehlt deshalb unter
„Gesendet“ alles, was bintafeln verschickt hat; nachlesen lässt es sich nur im Archiv „Gesendete
Mails“ (ADR 0124), und das nur für eine begrenzte Zeit.

## Entscheidung

- **Zuschaltbar:** `MailEinstellungen.gesendet_ablegen` mit `imap_server`, `imap_port` (993 =
  SSL/TLS, 143 = STARTTLS) und `gesendet_ordner`. Benutzername und Passwort sind die des
  Mailservers zum Senden; ein zweites Passwort gibt es nicht.
- **Nach dem Senden:** `apps.core.mail.senden()` legt die verschickte Mail per IMAP `APPEND`
  als gelesen ab. `Message-ID` und `Date` werden vor dem Senden festgelegt, damit die Kopie genau
  der verschickten Mail gleicht.
- **Ordner:** der eingetragene, sonst der vom Anbieter als `\Sent` gekennzeichnete (RFC 6154),
  sonst ein üblicher Name (`mail.UEBLICHE_ORDNER`). Ordnernamen werden als modifiziertes UTF-7
  (RFC 3501) gelesen und geschrieben. „Verbindung prüfen“ zeigt den Ordner und bietet die Ordner
  des Postfachs als Vorschläge an.
- **Nie mit Zugangsdaten:** Mails mit `vertraulich=True` (Link zum Passwort, Freigabe des
  Zugangs) werden nicht abgelegt – sonst stünde der Link in einem Postfach, das oft mehrere Leute
  lesen.
- **Ablage hält das Senden nicht auf:** Scheitert sie, gilt die Mail als gesendet. Der Grund steht
  in `GesendeteMail.ablage_fehler` und im Archiv als „nicht in ‚Gesendet‘“. Es gibt keinen zweiten
  Versuch.

## Begründung

Eine Blindkopie an die eigene Adresse wäre einfacher, landet aber im Posteingang statt unter
„Gesendet“. IMAP gibt es bei allen üblichen Anbietern mit denselben Zugangsdaten. Jede Mail öffnet
eine eigene kurze IMAP-Verbindung; bei Serienbriefen dauert das Senden dadurch etwas länger,
bleibt aber einfach und unabhängig von einer Verbindung, die zwischendurch abbricht.

## Nachtrag: Angebot und Genehmigung eines Wechsels stehen in „Gesendet“

Die Mail, mit der die Tafel einem Kunden einen Platz anbietet oder seinen Wechselwunsch genehmigt
(ADR 0175, 0182), ist `vertraulich`, weil ihr Link die Zusage auslöst – sie fehlte deshalb im
Ordner „Gesendet“, anders als jede andere Mail an Kunden. Sie wird jetzt abgelegt
(`mail.senden(..., ins_postfach=True)`): Der Link öffnet keinen Zugang zum Programm, sondern nur
die Seite mit dem einen Angebot, und wer das Postfach der Tafel liest, kann dieselbe Zusage ohnehin
im Programm eintragen. Im Mail-Archiv des Programms steht sie weiter ohne Inhalt. Mails mit
Zugangsdaten zum Programm (Einladung, neues Passwort) bleiben ausgenommen.

"""Gesammelte Benachrichtigungen verschicken, die fällig sind (ADR 0086). Läuft im App-Container
alle fünf Minuten (docker/entrypoint.sh); von Hand: python manage.py benachrichtigungen_senden"""

from django.core.management.base import BaseCommand

from apps.core import benachrichtigung


class Command(BaseCommand):
    help = "Fällige gesammelte Benachrichtigungen per Mail verschicken."

    def handle(self, *args, **options):
        from apps.core import spiegel

        if spiegel.aktiv():  # Notfall-Kopie (ADR 0270): nichts von selbst tun
            return
        # Bei der Gelegenheit: Wird die Festplatte voll? Dann einmal je Stufe eine Mail (ADR 0169)
        from apps.core import speicherplatz

        speicherplatz.melden(speicherplatz.stand())
        # Vorgemerkte Glückwünsche zum Geburtstag, deren Uhrzeit erreicht ist (ADR 0179)
        from apps.konten import geburtstagsmail

        gruesse = geburtstagsmail.faellige_senden()
        if gruesse:
            self.stdout.write(f"{gruesse} vorgemerkte Glückwunsch-Mail(s) verschickt.")
        # Länderliste für „Aufrufe aus dem Ausland“ im Antragsformular, einmal je Woche (ADR 0281)
        from apps.antraege import herkunftsland

        if herkunftsland.faellig_aktualisieren():
            self.stdout.write("Länderliste für das Antragsformular erneuert.")
        # Einladungen an Kunden: je laufender Einladung die nächste Portion (ADR 0280)
        from apps.ausgabe import einladung

        einladungen = einladung.faellige_senden()
        if einladungen:
            self.stdout.write(f"{einladungen} Einladung(en) an Kunden verschickt.")
        # Abgelaufene Anmeldungen beenden und im Anmeldeprotokoll eintragen (ADR 0254)
        from apps.konten import sitzungen

        sitzungen.beenden()
        # Was die eingeschalteten Module regelmäßig erledigen (z. B. gestrichene Touren melden)
        from apps.core import module

        an = module.eingeschaltet()
        for m in module.alle():
            if m.regelmaessig and m.kennung in an:
                m.regelmaessig()
        anzahl = benachrichtigung.senden()
        if anzahl:
            self.stdout.write(f"{anzahl} Mail(s) mit gesammelten Benachrichtigungen verschickt.")

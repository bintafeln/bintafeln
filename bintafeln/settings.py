"""Django-Einstellungen für bintafeln.

Alle installationsspezifischen Werte kommen aus Umgebungsvariablen (siehe .env.example).
Ist BINTAFELN_DOMAIN gesetzt, läuft bintafeln im Produktionsmodus mit TLS;
ist sie leer, im Entwicklungsmodus über http://IP.
"""

from pathlib import Path

from bintafeln import programm, umgebung

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = umgebung.text("DJANGO_SECRET_KEY")
DEBUG = umgebung.schalter("DJANGO_DEBUG", False)

DOMAIN = umgebung.text("BINTAFELN_DOMAIN", "")
PRODUKTION = bool(DOMAIN)

# Öffentliche Demo mit erfundenen Daten (ADR 0022): Hinweis auf jeder Seite, Zugangsdaten auf
# der Anmeldeseite, `manage.py demo_zuruecksetzen` erlaubt.
DEMO = umgebung.schalter("BINTAFELN_DEMO", False)
# Notfall-Kopie (ADR 0270): liest jede Nacht die Sicherung der Hauptinstallation ein und bleibt
# still (keine Mails, kein Push, kein Bankabruf). BEREIT = hier ist eine Kopie eingerichtet,
# auch wenn sie gerade als echte Installation läuft.
SPIEGEL = umgebung.schalter("BINTAFELN_SPIEGEL", False)
SPIEGEL_BEREIT = umgebung.schalter("BINTAFELN_SPIEGEL_BEREIT", False)
# Entwicklungsmodus im Heimnetz: zusätzlich https://ADRESSE mit eigenem Zertifikat (ADR 0041)
HEIMNETZ_ADRESSE = "" if PRODUKTION else umgebung.text("BINTAFELN_HEIMNETZ_ADRESSE", "")
DEMO_PASSWORT = umgebung.text("BINTAFELN_DEMO_PASSWORT", "")
# bintafeln-Verzeichnis (ADR 0089): wohin diese Tafel sich freiwillig meldet; ob diese
# Installation (die des Herausgebers) Meldungen annimmt
VERZEICHNIS_URL = umgebung.text("BINTAFELN_VERZEICHNIS_URL", "") or programm.VERZEICHNIS_URL
VERZEICHNIS_EMPFANG = umgebung.schalter("BINTAFELN_VERZEICHNIS_EMPFANG", False)
# Länderliste der Internetadressen für „Aufrufe aus dem Ausland“ im Antragsformular (ADR 0281)
LAENDERLISTE_V4 = umgebung.text("BINTAFELN_LAENDERLISTE_V4", "") or programm.LAENDERLISTE_V4
LAENDERLISTE_V6 = umgebung.text("BINTAFELN_LAENDERLISTE_V6", "") or programm.LAENDERLISTE_V6
# Kalender-Server (CalDAV) im eigenen Netz, die der Betreiber freigibt (ADR 0250)
KALENDER_SERVER = [h.lower() for h in umgebung.liste("BINTAFELN_KALENDER_SERVER")]
# Dienst „abruf“ für das Vereinsportal (ADR 0127); ohne Schlüssel gibt es nur das Hochladen
ABRUF_URL = umgebung.text("BINTAFELN_ABRUF_URL", "http://abruf:8700")
ABRUF_SCHLUESSEL = umgebung.text("BINTAFELN_ABRUF_SCHLUESSEL", "")
# Dienst „bank“ für die Kontoumsätze (ADR 0186); ohne Schlüssel gibt es das Modul nicht
BANK_URL = umgebung.text("BINTAFELN_BANK_URL", "http://bank:8701")
BANK_SCHLUESSEL = umgebung.text("BINTAFELN_BANK_SCHLUESSEL", "")

if PRODUKTION:
    ALLOWED_HOSTS = umgebung.liste("DJANGO_ALLOWED_HOSTS", [DOMAIN])
    CSRF_TRUSTED_ORIGINS = umgebung.liste("DJANGO_CSRF_TRUSTED_ORIGINS", [f"https://{DOMAIN}"])
else:
    # Entwicklungsmodus: Zugriff über beliebige IP im lokalen Netz.
    ALLOWED_HOSTS = umgebung.liste("DJANGO_ALLOWED_HOSTS", ["*"])
    CSRF_TRUSTED_ORIGINS = umgebung.liste("DJANGO_CSRF_TRUSTED_ORIGINS", [])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",  # Trigramm-Suche (pg_trgm) für den Kundenstamm-Abgleich
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "auditlog",
    "apps.konten",
    "apps.core",
    "apps.kunden",
    "apps.ausgabe",
    "apps.personal",
    "apps.antraege",
    "apps.statistik",
    "apps.adressen",
    "apps.spenden",
    "apps.mitglieder",
    "apps.serienbriefe",
    "apps.datenimport",
]

# Zuschaltbare Module (ADR 0049): eigene Apps mit modul.py; jede Tafel schaltet sie in den
# Tafel-Einstellungen ein oder aus.
BINTAFELN_MODULE = [
    "apps.aufruf",
    "apps.warteliste",
    "apps.wetter",
    "apps.wochenuebersicht",
    "apps.links",
    "apps.abrechnung",
    "apps.listen",
    "apps.fahrdienst",
    "apps.dienstplan",
    "apps.aushang",
    "apps.tickets",
    "apps.uebernahme",
    "apps.vereinsportal",
    "apps.angebote",
    "apps.touren",
    "apps.bank",
    "apps.gebaeude",
    "apps.kalender",
    "apps.newsletter",
    "apps.einladungen",
]
INSTALLED_APPS += BINTAFELN_MODULE

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.KopfzeilenMiddleware",
    "auditlog.middleware.AuditlogMiddleware",
    "apps.konten.middleware.HtmxAnmeldeMiddleware",
    "apps.core.middleware.EinrichtungMiddleware",
    "apps.core.module.ModulMiddleware",
    "apps.konten.middleware.PasswortAendernMiddleware",
    "apps.konten.middleware.ZweiFaktorMiddleware",
    "apps.konten.middleware.StellenKontoMiddleware",
    # Automatisches „Kommen“ am Arbeitsort (ADR 0231); nach der Zwei-Faktor-Prüfung
    "apps.core.druckansicht.DruckansichtMiddleware",
]

ROOT_URLCONF = "bintafeln.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.tafel",
            ],
        },
    },
]

WSGI_APPLICATION = "bintafeln.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": umgebung.text("POSTGRES_DB", "bintafeln"),
        "USER": umgebung.text("POSTGRES_USER", "bintafeln"),
        "PASSWORD": umgebung.text("POSTGRES_PASSWORD"),
        "HOST": umgebung.text("POSTGRES_HOST", "db"),
        "PORT": umgebung.text("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

# Gemeinsamer, dauerhafter Cache in der Datenbank (ADR 0093). Die App läuft mit mehreren
# gunicorn-Prozessen; ein prozesslokaler Speicher-Cache würde Zähler nicht teilen und bei jedem
# Update vergessen. Darauf bauen die Sperre nach zu vielen Anmeldeversuchen und weitere Drosseln.
# Die Tabelle legt die Migration core/0022 an.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "bintafeln_cache",
        # Die Vorgabe (300 Einträge) ließe sich mit Fehlversuchen unter erfundenen Namen füllen;
        # beim Aufräumen fiele dann der Zähler eines echten Kontos weg.
        "OPTIONS": {"MAX_ENTRIES": 100_000},
    }
}

AUTH_USER_MODEL = "konten.Benutzer"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    # Kein Leerzeichen: Am iPad setzt die Tastatur sonst nach einem Punkt oft eines unbemerkt ein
    {"NAME": "apps.konten.validierung.KeineLeerzeichenValidator"},
]

LOGIN_URL = "konten:anmelden"
# Bei ungültigem CSRF-Token (z. B. lange offene Seite) keine Sackgasse, sondern zurück zur
# frischen Anmeldung (ADR 0119).
CSRF_FAILURE_VIEW = "apps.core.fehler.csrf_fehler"
# Einladungs- und Zurücksetzen-Links gelten 3 Tage (ADR 0016).
PASSWORD_RESET_TIMEOUT = 3 * 24 * 60 * 60


def _otp_aussteller(geraet):
    from apps.konten.zwei_faktor import aussteller

    return aussteller(geraet)


# Name der Tafel als Aussteller in der Authenticator-App
OTP_TOTP_ISSUER = _otp_aussteller
LOGIN_REDIRECT_URL = "core:start"
LOGOUT_REDIRECT_URL = "konten:anmelden"

LANGUAGE_CODE = "de-de"
LANGUAGES = [("de", "Deutsch")]
TIME_ZONE = umgebung.text("BINTAFELN_ZEITZONE", "Europe/Berlin")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = Path(umgebung.text("BINTAFELN_STATIC_ROOT", str(BASE_DIR / "data" / "static")))
STATICFILES_DIRS = [BASE_DIR / "static"]
# Dateinamen mit Prüfsumme (bintafeln.3f9a1c.css): Nach einem Update lädt jeder Browser die
# neue Fassung, obwohl Caddy statische Dateien lange zwischenspeichern lässt.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
}

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(umgebung.text("BINTAFELN_MEDIA_ROOT", str(BASE_DIR / "data" / "media")))

# Statusdatei, die der Dienst "backup" nach jeder Sicherung schreibt.
SICHERUNG_STATUSDATEI = Path(
    umgebung.text("BINTAFELN_SICHERUNG_STATUS", str(BASE_DIR / "sicherungen" / "status.txt"))
)

# Gemeinsamer Ordner mit dem Dienst "updater" (Update aus der Oberfläche, ADR 0043)
BETRIEB_ORDNER = Path(umgebung.text("BINTAFELN_BETRIEB_ORDNER", str(BASE_DIR / "data" / "betrieb")))

# Ressourcen für den Ausweisprüf-Prozess (ADR 0107/0111): Er liest Fotos mit speicher- und
# rechenintensiven Bibliotheken (fastmrz/OpenCV/Tesseract). Auf einem kleinen Server läuft er
# daher mit niedriger Priorität, damit der Einlass flüssig bleibt, und – wenn gesetzt – mit einem
# harten Speicherdeckel, damit ein einzelner Nachweis nie den ganzen Speicher aufbraucht.
AUSWEIS_NICE = umgebung.ganzzahl("BINTAFELN_AUSWEIS_NICE", 10)
AUSWEIS_SPEICHER_MB = umgebung.ganzzahl("BINTAFELN_AUSWEIS_SPEICHER_MB", 0)  # 0 = kein Deckel

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Der Proxy (Caddy) setzt X-Forwarded-Proto; die App ist nur über ihn erreichbar.
# Der Import-Abgleich schickt je Feld und Eintrag eine Wahl (ADR 0078); Djangos Vorgabe von
# 1000 Formularfeldern reicht dafür nicht.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 20_000

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 10  # eine Schicht

if PRODUKTION:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_SSL_REDIRECT = False  # erledigt Caddy

# Änderungsprotokoll: Anfragen ohne angemeldeten Benutzer bleiben ohne Akteur.
AUDITLOG_INCLUDE_ALL_MODELS = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": umgebung.text("BINTAFELN_LOGLEVEL", "INFO")},
}

from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from apps.core import module

# Die Django-Verwaltung („/admin/“) gibt es bewusst nicht: Sie wird nicht gebraucht und umginge
# Papierkorb, Änderungsprotokoll und die Zuordnung zu Ausgabestellen.
urlpatterns = [
    path("konten/", include("apps.konten.urls")),
    path("kunden/", include("apps.kunden.urls")),
    path("ausgabe/", include("apps.ausgabe.urls")),
    path("statistik/", include("apps.statistik.urls")),
    path("adressen/", include("apps.adressen.urls")),
    path("spenden/", include("apps.spenden.urls")),
    path("mitglieder/", include("apps.mitglieder.urls")),
    path("serienbriefe/", include("apps.serienbriefe.urls")),
    path("personal/", include("apps.personal.urls")),
    path("antraege/", include("apps.antraege.urls")),
    path("import/", include("apps.datenimport.urls")),
    # Zuschaltbare Module (ADR 0049); ausgeschaltete sperrt die ModulMiddleware
    *[
        path(m.pfade[0].lstrip("/"), include(f"{app}.urls"))
        for app, m in zip(settings.BINTAFELN_MODULE, module.alle(), strict=True)
        if m.pfade
    ],
    *[
        path(pfad.lstrip("/"), include(urls))
        for m in module.alle()
        for pfad, urls in m.weitere_urls
    ],
    # Öffentlich, ohne Anmeldung (ADR 0024)
    path("antrag/", include("apps.antraege.urls_oeffentlich")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

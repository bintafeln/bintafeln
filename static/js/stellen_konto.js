// Tablet einer Ausgabestelle (ADR 0059, 0249): Nach 30 Minuten ohne Eingabe lädt die Seite neu;
// die StellenKontoMiddleware meldet dann ab, und es bleiben keine Kundendaten stehen.
// Als Eingabe zählt nur, was ein Mensch auslöst: Seitenaufruf, Formular, Suche, Klick. Abfragen,
// die die Seite von selbst stellt (alle 30 Sekunden Zähler im Menü, Post, Fortschritt), zählen
// nicht – sie bekommen kein Kennzeichen „X-Eingabe“ und starten die Zeit nicht neu.
(function () {
  "use strict";
  var skript = document.currentScript;
  var ms = (parseInt(skript && skript.dataset.sekunden, 10) || 1805) * 1000;
  var zeit = null;
  var letzteEingabe = 0;
  function neuLaden() {
    // „_still“: das Neuladen selbst ist keine Eingabe (sonst hielte ein zweiter Tab die
    // Anmeldung am Leben)
    var adresse = new URL(window.location.href);
    adresse.searchParams.set("_still", "1");
    window.location.replace(adresse.toString());
  }
  function starten() {
    if (zeit) window.clearTimeout(zeit);
    zeit = window.setTimeout(neuLaden, ms);
  }
  starten();
  ["keydown", "pointerdown", "input", "change"].forEach(function (art) {
    document.addEventListener(art, function (e) {
      if (e.isTrusted) letzteEingabe = Date.now();
    }, true);
  });
  document.addEventListener("htmx:configRequest", function (e) {
    var ausloeser = e.detail && e.detail.triggeringEvent;
    var vonHand = (ausloeser && ausloeser.isTrusted) || Date.now() - letzteEingabe < 3000;
    if (!vonHand) return;  // Abfrage im Hintergrund
    e.detail.headers["X-Eingabe"] = "1";
    starten();
  });
})();

// Kalender (ADR 0256): Farbe einer Quelle frei wählen. Das Farbfeld vor jedem Kalender öffnet die
// Farbauswahl des Geräts; die gewählte Farbe gilt sofort im Kalender und wird am Konto gemerkt.
(function () {
  "use strict";
  var formular = document.querySelector("form[data-kalender-farben]");
  if (!formular) return;
  document.querySelectorAll("input.kal-farbwahl[data-quelle]").forEach(function (feld) {
    var quelle = feld.getAttribute("data-quelle");
    // Beim Ziehen im Farbfeld schon anzeigen, gespeichert wird beim Schließen („change“)
    feld.addEventListener("input", function () {
      document.querySelectorAll("[data-kal-quelle]").forEach(function (el) {
        if (el.getAttribute("data-kal-quelle") === quelle) el.style.setProperty("--kal", feld.value);
      });
    });
    feld.addEventListener("change", function () {
      formular.elements.quelle.value = quelle;
      formular.elements.farbe.value = feld.value;
      if (formular.requestSubmit) formular.requestSubmit(); else formular.submit();
    });
  });
})();

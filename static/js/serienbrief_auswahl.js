// Serienbrief erstellen: Empfänger einzeln an- und abhaken. Die Häkchen gehören zum Formular
// darüber (form="sb-form"); hier nur „Alle“/„Keinen“ (Knöpfe und Kästchen im Tabellenkopf) und
// die mitlaufende Anzahl in den Knöpfen. Sortieren und Suchen tun sortieren.js und
// tabellen_suche.js wie in allen Listen: Die Suche blendet nur aus, ausgeblendete behalten ihren
// Haken. „Alle“/„Keinen“ gelten bei einer Suche nur für die gezeigten Treffer.
(function () {
  "use strict";

  var liste = document.getElementById("sb-empfaenger");
  if (!liste) return;

  var suche = document.getElementById("sb-suche");
  var kopf = liste.querySelector("[data-sb-kopf]");

  function haken() { return liste.querySelectorAll('input[type="checkbox"][name="an"]'); }

  function gezeigt() {
    return Array.prototype.filter.call(haken(), function (h) {
      return !h.closest("tr").hidden;
    });
  }

  function zaehlen() {
    var anzahl = 0;
    haken().forEach(function (h) { if (h.checked) anzahl += 1; });
    document.querySelectorAll("[data-sb-anzahl]").forEach(function (e) {
      e.textContent = String(anzahl);
    });
    if (kopf) {
      var sichtbar = gezeigt();
      kopf.checked = sichtbar.length > 0 && sichtbar.every(function (h) { return h.checked; });
    }
  }

  function alle(an) {
    gezeigt().forEach(function (h) { h.checked = an; });
    zaehlen();
  }

  liste.addEventListener("change", function (e) {
    if (e.target === kopf) alle(kopf.checked);
    else zaehlen();
  });
  document.querySelectorAll("[data-sb-alle]").forEach(function (knopf) {
    knopf.addEventListener("click", function () {
      alle(knopf.getAttribute("data-sb-alle") === "1");
    });
  });
  if (suche) {
    suche.addEventListener("input", function () { setTimeout(zaehlen, 0); });
    // Enter in der Suche schickt nicht das Formular ab
    suche.addEventListener("keydown", function (e) { if (e.key === "Enter") e.preventDefault(); });
  }
  zaehlen();
})();

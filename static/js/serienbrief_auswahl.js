// Serienbrief erstellen: Empfänger einzeln an- und abhaken. Die Häkchen gehören zum Formular
// darüber (form="sb-form"); hier nur „Alle“/„Keinen“, die mitlaufende Anzahl in den Knöpfen und
// die Suche: Sie blendet nur aus, ausgeblendete behalten ihren Haken. „Alle“/„Keinen“ gelten bei
// einer Suche nur für die gezeigten Treffer.
(function () {
  "use strict";

  var liste = document.getElementById("sb-empfaenger");
  if (!liste) return;

  var suche = document.getElementById("sb-suche");
  var treffer = document.getElementById("sb-treffer");

  function haken() { return liste.querySelectorAll('input[type="checkbox"][name="an"]'); }

  function gezeigt() {
    return Array.prototype.filter.call(haken(), function (h) {
      return !h.closest("li").hidden;
    });
  }

  // Groß-/Kleinschreibung und Umlaute egal: „muller“ findet „Müller“, „mueller“ auch
  function einfach(text) {
    return (text || "").toLowerCase()
      .replace(/ä/g, "a").replace(/ö/g, "o").replace(/ü/g, "u").replace(/ß/g, "ss")
      .replace(/ae/g, "a").replace(/oe/g, "o").replace(/ue/g, "u")
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }

  function filtern() {
    var woerter = einfach(suche.value).split(/\s+/).filter(Boolean);
    var anzahl = 0;
    liste.querySelectorAll("li").forEach(function (zeile) {
      var name = einfach(zeile.getAttribute("data-sb-name"));
      var passt = woerter.every(function (w) { return name.indexOf(w) >= 0; });
      zeile.hidden = !passt;
      if (passt) anzahl += 1;
    });
    treffer.hidden = !woerter.length;
    treffer.textContent = anzahl === 1 ? "1 Treffer" : anzahl + " Treffer";
  }

  function zaehlen() {
    var anzahl = 0;
    haken().forEach(function (h) { if (h.checked) anzahl += 1; });
    document.querySelectorAll("[data-sb-anzahl]").forEach(function (e) {
      e.textContent = String(anzahl);
    });
  }

  liste.addEventListener("change", zaehlen);
  document.querySelectorAll("[data-sb-alle]").forEach(function (knopf) {
    knopf.addEventListener("click", function () {
      var an = knopf.getAttribute("data-sb-alle") === "1";
      gezeigt().forEach(function (h) { h.checked = an; });
      zaehlen();
    });
  });
  if (suche) {
    suche.addEventListener("input", filtern);
    // Enter in der Suche schickt nicht das Formular ab
    suche.addEventListener("keydown", function (e) { if (e.key === "Enter") e.preventDefault(); });
  }
  zaehlen();
})();

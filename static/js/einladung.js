// Kunden einladen (ADR 0280): Empfänger in der Vorschau suchen, alle/keinen anhaken, mitzählen und
// vor dem Senden nachfragen. Die Suche blendet nur aus – ausgeblendete behalten ihren Haken;
// „Alle“/„Keinen“ gelten bei einer Suche nur für die gezeigten Zeilen.
(function () {
  "use strict";

  var formular = document.getElementById("einladung-form");
  if (!formular) return;
  var suche = document.getElementById("einladung-suche");
  var anzahl = document.getElementById("einladung-anzahl");
  var senden = document.getElementById("einladung-senden");
  var zeilen = Array.prototype.slice.call(formular.querySelectorAll("#einladung-empfaenger tbody tr"));

  function einfach(text) {
    return (text || "").toLowerCase()
      .replace(/ä/g, "a").replace(/ö/g, "o").replace(/ü/g, "u").replace(/ß/g, "ss")
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }

  function haken(zeile) { return zeile.querySelector('input[name="an"]'); }

  function zaehlen() {
    var an = zeilen.filter(function (z) { return haken(z).checked; }).length;
    anzahl.textContent = an + " von " + zeilen.length + " angehakt";
    senden.disabled = an === 0;
  }

  function filtern() {
    var woerter = einfach(suche.value).split(/\s+/).filter(Boolean);
    zeilen.forEach(function (z) {
      var text = einfach(z.getAttribute("data-suche"));
      z.hidden = !woerter.every(function (w) { return text.indexOf(w) >= 0; });
    });
  }

  suche.addEventListener("input", filtern);
  // die Eingabetaste im Suchfeld darf nicht senden
  suche.addEventListener("keydown", function (e) { if (e.key === "Enter") e.preventDefault(); });
  formular.addEventListener("change", zaehlen);
  formular.querySelectorAll("[data-einladung-alle]").forEach(function (knopf) {
    knopf.addEventListener("click", function () {
      var an = knopf.getAttribute("data-einladung-alle") === "1";
      zeilen.forEach(function (z) { if (!z.hidden) haken(z).checked = an; });
      zaehlen();
    });
  });
  senden.addEventListener("click", function (e) {
    var an = zeilen.filter(function (z) { return haken(z).checked; }).length;
    var frage = senden.getAttribute("data-bestaetigen").replace("angehakten Kunden", an + " angehakten Kunden");
    if (!window.confirm(frage)) e.preventDefault();
  });
  zaehlen();
})();

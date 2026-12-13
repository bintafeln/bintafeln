// Angehakte Beträge mitrechnen: zeigt neben dem Knopf, was die angehakten Zeilen zusammen ergeben
// und was bis zum Zielbetrag fehlt (Formular mit data-summe-ziel, Kästchen mit data-betrag).
(function () {
  "use strict";
  function cent(text) { return Math.round(parseFloat(String(text).replace(",", ".")) * 100) || 0; }
  function euro(c) { return (c / 100).toFixed(2).replace(".", ",") + " €"; }
  document.querySelectorAll("form[data-summe-ziel]").forEach(function (form) {
    var anzeige = form.querySelector("[data-summe-anzeige]");
    if (!anzeige) { return; }
    var ziel = Math.abs(cent(form.dataset.summeZiel));
    function rechnen() {
      var summe = 0;
      form.querySelectorAll("input[data-betrag]:checked").forEach(function (k) {
        summe += Math.abs(cent(k.dataset.betrag));
      });
      var rest = ziel - summe;
      anzeige.textContent = "Angehakt: " + euro(summe) +
        (rest === 0 ? " – stimmt." : rest > 0 ? " – es fehlen " + euro(rest) + "." : " – " + euro(-rest) + " zu viel.");
    }
    form.addEventListener("change", rechnen);
    rechnen();
  });
})();

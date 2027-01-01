// Sammellastschrift aufteilen (ADR 0192) und Lastschriften zuordnen (ADR 0199): Suchzeile über der
// Liste (blendet nur Zeilen aus, die Haken bleiben) und die Summe oben neben den Rhythmen, die bei jedem Haken gleich
// mitrechnet – ohne „Summe neu berechnen“. Die Seite schließt sich so an: Suchfeld mit
// data-sammel-suche, Anzeige #sammel-summe mit data-gesamt (Betrag des Eingangs), je Zeile die
// Betragszelle mit data-wert.
(function () {
  "use strict";
  var form = document.getElementById("sammel-form");
  if (!form) return;
  var tabelle = document.getElementById("sammel-abos");
  var anzeige = document.getElementById("sammel-summe");

  function euro(cent) {
    var text = (Math.abs(cent) / 100).toFixed(2).replace(".", ",");
    return (cent < 0 ? "-" : "") + text.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  function rechnen() {
    if (!anzeige) return;
    var anzahl = 0;
    var summe = 0;
    tabelle.querySelectorAll("tbody tr").forEach(function (zeile) {
      var haken = zeile.querySelector("input[type=checkbox]");
      var betrag = zeile.querySelector("[data-wert][data-betrag]");
      if (haken && haken.checked && betrag) {
        anzahl += 1;
        summe += Math.round(Number(betrag.dataset.wert) * 100);
      }
    });
    var differenz = Math.round(Number(anzeige.dataset.gesamt) * 100) - summe;
    anzeige.querySelector("[data-anzahl]").textContent = anzahl;
    anzeige.querySelector("[data-summe]").textContent = euro(summe);
    var marke = anzeige.querySelector("[data-differenz]");
    marke.className = differenz === 0 ? "marke-ok" : "marke-warnung";
    marke.textContent = differenz === 0 ? "stimmt genau"
      : euro(differenz) + " € Unterschied zum Eingang";
  }

  tabelle.addEventListener("change", function (ereignis) {
    if (ereignis.target.type === "checkbox") rechnen();
  });

  var suche = form.querySelector("[data-sammel-suche]");
  if (suche) {
    var filtern = function () {
      var woerter = suche.value.toLowerCase().split(/\s+/).filter(Boolean);
      tabelle.querySelectorAll("tbody tr").forEach(function (zeile) {
        var text = zeile.textContent.toLowerCase();
        zeile.hidden = !woerter.every(function (wort) { return text.indexOf(wort) >= 0; });
      });
    };
    suche.addEventListener("input", filtern);
    // Enter in der Suche schickt das Formular nicht ab
    suche.addEventListener("keydown", function (ereignis) {
      if (ereignis.key === "Enter") ereignis.preventDefault();
    });
    filtern();
  }
})();

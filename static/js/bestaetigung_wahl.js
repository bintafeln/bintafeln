// Adressseite: Zuwendungsbestätigung nur für die links angehakten Spenden. Je Jahr mit Haken
// erscheint in der Box ein Knopf; er öffnet den Vorgang „erstellen und verschicken“ mit genau
// diesen Spenden (?nur=…). Kästchen: input[data-bestaetigbar] mit data-jahr und data-betrag.
(function () {
  "use strict";

  function euro(cent) {
    var text = (cent / 100).toFixed(2).replace(".", ",");
    return text.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + " €";
  }

  function zeichnen() {
    var box = document.getElementById("bescheinigungen");
    var ziel = document.getElementById("bestaetigung-wahl");
    if (!box || !ziel) return;
    var jahre = {};
    document.querySelectorAll("input[data-bestaetigbar]:checked").forEach(function (k) {
      var j = jahre[k.dataset.jahr] || (jahre[k.dataset.jahr] = { pks: [], cent: 0 });
      j.pks.push(k.value);
      j.cent += Math.round(Number(k.dataset.betrag) * 100);
    });
    ziel.textContent = "";
    Object.keys(jahre).sort().reverse().forEach(function (jahr) {
      var j = jahre[jahr];
      var a = document.createElement("a");
      a.className = "knopf";
      a.href = box.dataset.adresse.replace("/0/", "/" + j.pks[0] + "/") + "?nur=" + j.pks.join(",");
      a.textContent = (j.pks.length > 1 ? "Sammelbestätigung " : "Bestätigung ") + jahr +
        " erstellen und verschicken ";
      var klein = document.createElement("small");
      klein.textContent = "(" + j.pks.length + (j.pks.length > 1 ? " Spenden, " : " Spende, ") +
        euro(j.cent) + ")";
      a.appendChild(klein);
      a.setAttribute("data-erklaerung", "Öffnet den Vorgang für genau diese " + j.pks.length +
        (j.pks.length > 1 ? " angehakten Spenden" : " angehakte Spende") +
        ": erst zusammenstellen, dann die Vorschau. Ausgestellt und verschickt wird erst dort.");
      ziel.appendChild(a);
    });
    if (window.erklaerungen) window.erklaerungen();
    var leer = document.getElementById("bestaetigung-leer");
    if (leer) leer.hidden = ziel.childElementCount > 0;
  }

  document.addEventListener("change", function (e) {
    // erst nach auswahl.js („alle an- oder abhaken“ setzt die Kästchen im selben Ereignis)
    if (e.target.matches("input[type=checkbox]")) setTimeout(zeichnen, 0);
  });
  document.addEventListener("DOMContentLoaded", zeichnen);
  window.addEventListener("pageshow", zeichnen);
})();

// Seite „Platz anbieten“: Kundengruppe in einer breiten Liste wählen. Ein Klick irgendwo in die
// Zeile wählt sie; die Knöpfe darüber zeigen nur die Gruppen der angetippten Wochentage (mehrere
// Tage zugleich möglich, „Alle Tage“ hebt die Auswahl auf).
(function () {
  "use strict";
  var tabelle = document.getElementById("platzwahl");
  if (!tabelle) return;
  var zeilen = Array.prototype.slice.call(tabelle.querySelectorAll("tbody tr"));
  var leer = document.getElementById("platzwahl-leer");

  function markieren() {
    zeilen.forEach(function (z) {
      var feld = z.querySelector("input[type=radio]");
      z.classList.toggle("ist-gewaehlt", !!feld && feld.checked);
    });
  }

  tabelle.addEventListener("click", function (ereignis) {
    var zeile = ereignis.target.closest("tbody tr");
    if (!zeile || ereignis.target.closest("label")) return;
    var feld = zeile.querySelector("input[type=radio]");
    if (feld && ereignis.target !== feld) {
      feld.checked = true;
      feld.dispatchEvent(new Event("change", { bubbles: true }));
    }
  });
  tabelle.addEventListener("change", markieren);
  markieren();

  var wahl = document.getElementById("tagwahl");
  if (!wahl) return;
  var knoepfe = Array.prototype.slice.call(wahl.querySelectorAll("button[data-tag]"));

  function gedrueckt(knopf, an) {
    knopf.setAttribute("aria-pressed", an ? "true" : "false");
    knopf.classList.toggle("knopf-zweitrangig", !an);
  }

  function filtern() {
    var tage = knoepfe.filter(function (k) {
      return k.dataset.tag && k.getAttribute("aria-pressed") === "true";
    }).map(function (k) { return k.dataset.tag; });
    var sichtbar = 0;
    zeilen.forEach(function (z) {
      var eigene = (z.dataset.tage || "").split(" ");
      var zeigen = !tage.length || tage.some(function (t) { return eigene.indexOf(t) !== -1; });
      var feld = z.querySelector("input[type=radio]");
      // eine schon gewählte Zeile bleibt stehen, sonst ginge die Wahl unsichtbar mit
      if (feld && feld.checked) zeigen = true;
      z.hidden = !zeigen;
      if (zeigen) sichtbar += 1;
    });
    if (leer) leer.hidden = sichtbar > 0;
  }

  wahl.addEventListener("click", function (ereignis) {
    var knopf = ereignis.target.closest("button[data-tag]");
    if (!knopf) return;
    if (!knopf.dataset.tag) {
      knoepfe.forEach(function (k) { gedrueckt(k, !k.dataset.tag); });
    } else {
      gedrueckt(knopf, knopf.getAttribute("aria-pressed") !== "true");
      var einer = knoepfe.some(function (k) {
        return k.dataset.tag && k.getAttribute("aria-pressed") === "true";
      });
      gedrueckt(knoepfe[0], !einer);
    }
    filtern();
  });
})();

// Abschnitte einer Statistikseite ohne Löcher (ADR 0225, Nachtrag): Im Raster .statistik-raster
// begann jede Zeile auf der Höhe der höchsten Karte der Zeile davor – neben einer hohen Karte
// blieb unter einer niedrigen ein Loch. Hier bekommt jede Karte so viele feine Rasterzeilen, wie
// sie hoch ist; die nächste Karte rückt dann in die Spalte, in der zuerst Platz ist, direkt unter
// die Karte darüber. Die Reihenfolge bleibt die gewählte. Ohne JavaScript bleibt das alte Raster.
(function () {
  "use strict";
  var SCHRITT = 4; // Höhe einer feinen Rasterzeile in Pixeln (siehe .raster-dicht in bintafeln.css)

  function abstand(raster) {
    var wert = parseFloat(getComputedStyle(raster).columnGap);
    return isNaN(wert) ? 16 : wert;
  }

  function messen(raster, karte) {
    var hoehe = karte.getBoundingClientRect().height;
    if (!hoehe) return; // ausgeblendet
    var zeilen = Math.ceil((hoehe + abstand(raster)) / SCHRITT);
    if (karte.dataset.rasterZeilen === String(zeilen)) return;
    karte.dataset.rasterZeilen = String(zeilen);
    karte.style.gridRowEnd = "span " + zeilen;
  }

  function einrichten(raster) {
    if (raster.classList.contains("raster-dicht") || !window.ResizeObserver) return;
    raster.classList.add("raster-dicht");
    var groesse = new ResizeObserver(function (eintraege) {
      eintraege.forEach(function (e) { messen(raster, e.target); });
    });
    function aufnehmen(karte) {
      if (karte.nodeType !== 1) return;
      messen(raster, karte);
      groesse.observe(karte);
    }
    Array.prototype.forEach.call(raster.children, aufnehmen);
    // Karten, die htmx austauscht, kommen als neue Elemente: auch sie brauchen ihre Höhe
    new MutationObserver(function (aenderungen) {
      aenderungen.forEach(function (a) {
        Array.prototype.forEach.call(a.addedNodes, aufnehmen);
      });
    }).observe(raster, { childList: true });
  }

  function alle() {
    Array.prototype.forEach.call(document.querySelectorAll(".statistik-raster"), einrichten);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", alle);
  else alle();
})();

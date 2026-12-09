// Auswahlfelder mit data-optionen="<id eines <template>>": Die Einträge stehen nur einmal auf der
// Seite und kommen erst ins Feld, wenn man es antippt, anklickt oder mit der Tastatur ansteuert.
// So bleibt eine lange Liste (z. B. Kontoumsätze mit einer Kategorie-Auswahl je Zeile) klein und
// lädt schnell.
(function () {
  "use strict";
  function fuellen(e) {
    var feld = e.target;
    if (!feld || feld.tagName !== "SELECT" || !feld.dataset.optionen) return;
    var vorlage = document.getElementById(feld.dataset.optionen);
    delete feld.dataset.optionen;
    if (vorlage && vorlage.content) feld.appendChild(vorlage.content.cloneNode(true));
  }
  ["focusin", "pointerdown", "mousedown", "touchstart", "keydown"].forEach(function (art) {
    document.addEventListener(art, fuellen, { capture: true, passive: true });
  });
})();

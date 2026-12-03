// Lädt irgendwo auf der Seite ein Bereich nach (htmx) und liegt er über dem, was man gerade
// sieht, bleibt die Seite stehen: Was unter dem Bereich folgt, steht danach an derselben Stelle
// im Fenster wie vorher. Sonst rutscht die Liste unter dem Finger weg, und der Klick trifft eine
// andere Zeile. Manche Browser (Safari, iPad) gleichen das nicht von selbst aus. Gilt für jede
// Seite; `data-stehenbleiben` an einem Bereich erzwingt es auch, wenn er noch halb zu sehen ist.
(function () {
  "use strict";
  var merk = null;

  function danach(el) {
    while (el && !el.nextElementSibling) el = el.parentElement;
    return el ? el.nextElementSibling : null;
  }

  function ausgleichen() {
    if (!merk || !merk.anker.isConnected) return;
    var d = merk.anker.getBoundingClientRect().top - merk.oben;
    if (Math.abs(d) >= 1) window.scrollBy(0, d);
  }

  document.addEventListener("htmx:beforeSwap", function (e) {
    var ziel = e.detail && e.detail.target;
    merk = null;
    if (!ziel || !ziel.getBoundingClientRect) return;
    var r = ziel.getBoundingClientRect();
    if (r.top >= 0) return; // der Bereich beginnt im Fenster: nichts rutscht
    // ragt er weit ins Fenster, schaut man ihn gerade an (Treffer einer Suche) – dann nicht
    if (r.bottom > window.innerHeight / 3 && !ziel.hasAttribute("data-stehenbleiben")) return;
    var anker = danach(ziel);
    if (anker) merk = { anker: anker, oben: anker.getBoundingClientRect().top };
  });
  document.addEventListener("htmx:afterSwap", ausgleichen);
  document.addEventListener("htmx:afterSettle", function () {
    ausgleichen();
    merk = null;
  });
})();

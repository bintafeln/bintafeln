// Finanzbericht als Präsentation (ADR 0263): eine Folie nach der anderen, jede baut sich Schritt
// für Schritt auf (Elemente mit data-schritt). Weiter mit Pfeil rechts/unten, Leertaste, Bild ab,
// Eingabe oder Klick; zurück mit Pfeil links/oben, Bild auf oder Rücktaste; Pos1/Ende springen;
// F schaltet das Vollbild. Die Folie steht in der Adresse (#3), damit Neuladen dort bleibt.
(function () {
  "use strict";
  var folien = Array.prototype.slice.call(document.querySelectorAll(".folie"));
  if (!folien.length) return;
  document.body.classList.add("mit-js");
  var stand = document.getElementById("fb-stand");
  var nr = 0;
  var gezeigt = 0;

  function schritte(folie) {
    return Array.prototype.slice.call(folie.querySelectorAll("[data-schritt]"));
  }

  function zeigen(neu, alle) {
    nr = Math.max(0, Math.min(folien.length - 1, neu));
    folien.forEach(function (folie, i) {
      folie.classList.toggle("aktiv", i === nr);
    });
    var liste = schritte(folien[nr]);
    gezeigt = alle ? liste.length : 0;
    liste.forEach(function (el, i) {
      el.classList.toggle("da", i < gezeigt);
    });
    melden();
  }

  function melden() {
    if (stand) stand.textContent = "Folie " + (nr + 1) + " von " + folien.length;
    try {
      history.replaceState(null, "", "#" + (nr + 1));
    } catch (fehler) { /* ohne Verlauf: dann eben nicht */ }
  }

  function weiter() {
    var liste = schritte(folien[nr]);
    if (gezeigt < liste.length) {
      liste[gezeigt].classList.add("da");
      gezeigt += 1;
    } else if (nr < folien.length - 1) {
      zeigen(nr + 1, false);
    }
  }

  function zurueck() {
    var liste = schritte(folien[nr]);
    if (gezeigt > 0) {
      gezeigt -= 1;
      liste[gezeigt].classList.remove("da");
    } else if (nr > 0) {
      zeigen(nr - 1, true);
    }
  }

  function vollbild() {
    if (document.fullscreenElement) {
      document.exitFullscreen();
    } else if (document.documentElement.requestFullscreen) {
      document.documentElement.requestFullscreen().catch(function () { /* nicht erlaubt */ });
    }
  }

  document.addEventListener("keydown", function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    var ziel = e.target;
    if (ziel && /^(INPUT|SELECT|TEXTAREA)$/.test(ziel.tagName)) return;
    var taste = e.key;
    if (["ArrowRight", "ArrowDown", " ", "PageDown", "Enter"].indexOf(taste) >= 0) {
      if (taste === "Enter" && ziel && /^(A|BUTTON)$/.test(ziel.tagName)) return;
      weiter();
    } else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].indexOf(taste) >= 0) {
      zurueck();
    } else if (taste === "Home") {
      zeigen(0, false);
    } else if (taste === "End") {
      zeigen(folien.length - 1, true);
    } else if (taste === "f" || taste === "F") {
      vollbild();
    } else {
      return;
    }
    e.preventDefault();
  });

  document.getElementById("fb-folien").addEventListener("click", function (e) {
    if (e.target.closest("a, button, select, input")) return;
    weiter();
  });
  document.getElementById("fb-weiter").addEventListener("click", weiter);
  document.getElementById("fb-zurueck").addEventListener("click", zurueck);
  document.getElementById("fb-vollbild").addEventListener("click", vollbild);
  var jahr = document.getElementById("fb-jahr");
  if (jahr) {
    jahr.addEventListener("change", function () {
      jahr.form.submit();
    });
  }

  function ausAdresse() {
    var start = parseInt((location.hash || "").replace("#", ""), 10);
    if (start - 1 !== nr) zeigen(start > 0 ? start - 1 : 0, start > 1);
  }
  nr = -1;
  ausAdresse();
  window.addEventListener("hashchange", ausAdresse);
})();

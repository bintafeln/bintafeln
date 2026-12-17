// Seite herunterziehen und loslassen = neu laden (wie F5). Für Tablets und Handys, vor allem im
// Vollbild (Kiosk, App vom Home-Bildschirm), wo es keinen Knopf zum Neuladen gibt. Gilt auf jeder
// Seite; sonst bleibt alles, wie es ist (dieselbe Adresse, dieselben Filter).
// Nicht geladen wird, solange etwas verloren ginge: ungespeicherte Eingaben in einem Formular ohne
// sofortiges Speichern, ein offener Dialog, eine Unterschrift. Seiten oder Bereiche mit
// data-ohne-ziehen sind ausgenommen.
(function () {
  "use strict";
  if (!("ontouchstart" in window) && !(navigator.maxTouchPoints > 0)) return;
  var SCHWELLE = 90;   // px, ab hier lädt das Loslassen neu
  var HOECHSTENS = 140;
  var start = null;    // {x, y} des Fingers, solange gezogen werden kann
  var weg = 0;
  var anzeige = null;
  var geaendert = false;

  // das eigene Neuladen des Browsers abstellen, sonst lädt Chrome auf Android doppelt
  document.documentElement.style.overscrollBehaviorY = "contain";

  // ungespeicherte Eingaben merken: nur Formulare, die abgeschickt werden müssen (nicht GET-Filter,
  // nicht sofort speichernde)
  document.addEventListener("input", function (e) {
    var form = e.target && e.target.closest ? e.target.closest("form") : null;
    if (!form || form.hasAttribute("data-autosave")) return;
    if ((form.getAttribute("method") || "get").toLowerCase() !== "post") return;
    geaendert = true;
  }, true);
  document.addEventListener("submit", function () { geaendert = false; }, true);

  function oben() {
    var vv = window.visualViewport;
    return window.scrollY <= 0 && (!vv || vv.pageTop <= 0);
  }
  // rollt unter dem Finger etwas Eigenes (Liste, Dialog), gehört das Ziehen dorthin
  function gesperrt(el) {
    for (; el && el !== document.documentElement; el = el.parentElement) {
      if (el.hasAttribute("data-ohne-ziehen") || el.tagName === "CANVAS" || el.tagName === "DIALOG") return true;
      if (el.tagName === "IFRAME" || el.tagName === "TEXTAREA") return true;
      if (el !== document.body && el.scrollTop > 0) return true;
    }
    return !!document.querySelector("dialog[open]") || document.body.hasAttribute("data-ohne-ziehen");
  }
  function zeigen() {
    if (!anzeige) {
      anzeige = document.createElement("div");
      anzeige.className = "ziehen-anzeige";
      anzeige.setAttribute("aria-live", "polite");
      document.body.appendChild(anzeige);
    }
    var bereit = weg >= SCHWELLE;
    anzeige.textContent = geaendert ? "Erst speichern – Eingaben gingen sonst verloren"
      : (bereit ? "↻ Loslassen zum Aktualisieren" : "↓ Zum Aktualisieren ziehen");
    anzeige.classList.toggle("bereit", bereit && !geaendert);
    anzeige.style.transform = "translate(-50%, " + (Math.min(weg, HOECHSTENS) - 60) + "px)";
    anzeige.style.opacity = String(Math.min(1, weg / 40));
  }
  function weg_damit() {
    if (anzeige) { anzeige.remove(); anzeige = null; }
    start = null; weg = 0;
  }

  document.addEventListener("touchstart", function (e) {
    start = null;
    if (e.touches.length !== 1 || !oben() || gesperrt(e.target)) return;
    start = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    weg = 0;
  }, { passive: true });

  document.addEventListener("touchmove", function (e) {
    if (!start) return;
    if (e.touches.length !== 1) { weg_damit(); return; }
    var dx = e.touches[0].clientX - start.x, dy = e.touches[0].clientY - start.y;
    // nur gerade nach unten, und nur solange die Seite ganz oben steht
    if (dy <= 0 || Math.abs(dx) > Math.abs(dy) || !oben()) { weg_damit(); return; }
    weg = dy / 1.6;  // etwas Widerstand
    if (weg > 12) zeigen();
  }, { passive: true });

  document.addEventListener("touchend", function () {
    if (!start) return;
    var laden = weg >= SCHWELLE && !geaendert;
    if (!laden) { weg_damit(); return; }
    start = null;
    if (anzeige) { anzeige.textContent = "↻ Wird aktualisiert …"; }
    window.location.reload();
  }, { passive: true });
  document.addEventListener("touchcancel", weg_damit, { passive: true });
})();

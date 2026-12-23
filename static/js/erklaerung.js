// Erklärung an Knöpfen (ADR 0283): Ein Knopf oder Link mit data-erklaerung="…" zeigt beim
// Überfahren mit der Maus oder beim Ansteuern mit der Tastatur eine Sprechblase, die sagt, was
// beim Drücken passiert. Geräte ohne Maus (Tablet, Handy) bekommen daneben ein kleines „?“ zum
// Antippen. Das „?“ an Feldern (class="feld-tipp" mit title) zeigt seinen Text ebenso beim
// Antippen. Nachgeladene oder per Skript erzeugte Knöpfe: window.erklaerungen() aufrufen.
(function () {
  "use strict";
  var blase = null;
  var gezeigt = null;
  var warten = 0;
  var ort = null; // wo der Knopf stand, als die Blase erschien
  var ohneMaus = window.matchMedia && window.matchMedia("(hover: none)").matches;

  function anlegen() {
    if (blase) return blase;
    blase = document.createElement("div");
    blase.className = "erklaerung-blase";
    blase.id = "erklaerung-blase";
    blase.setAttribute("role", "tooltip");
    blase.hidden = true;
    document.body.appendChild(blase);
    return blase;
  }

  function zeigen(ziel) {
    var text = ziel.getAttribute("data-erklaerung");
    if (!text) return;
    anlegen().textContent = text;
    blase.hidden = false;
    gezeigt = ziel;
    ziel.setAttribute("aria-describedby", "erklaerung-blase");
    var r = ziel.getBoundingClientRect();
    ort = { oben: r.top, links: r.left };
    var breite = blase.offsetWidth;
    var links = Math.max(8, Math.min(r.left, window.innerWidth - breite - 8));
    var oben = r.bottom + 8;
    if (oben + blase.offsetHeight > window.innerHeight - 8) oben = Math.max(8, r.top - blase.offsetHeight - 8);
    blase.style.left = links + "px";
    blase.style.top = oben + "px";
  }

  function verbergen() {
    window.clearTimeout(warten);
    if (gezeigt) gezeigt.removeAttribute("aria-describedby");
    gezeigt = null;
    if (blase) blase.hidden = true;
  }

  function zielVon(e) {
    return e.target && e.target.closest ? e.target.closest("[data-erklaerung]") : null;
  }

  // Das „?“ an Feldern (.feld-tipp): zeigt seinen Text beim Antippen oder Anklicken in derselben
  // Blase – der Hinweis des Browsers (title) erscheint auf Tablet und Handy nie.
  function tipps() {
    document.querySelectorAll(".feld-tipp[title]").forEach(function (tipp) {
      tipp.setAttribute("data-erklaerung", tipp.getAttribute("title"));
      tipp.dataset.erklaerungFrage = "1"; // ist selbst das „?“, bekommt kein zweites
      tipp.addEventListener("click", function (e) {
        e.preventDefault(); // steht im <label>: das Feld soll dabei nicht angewählt werden
        e.stopPropagation();
        if (gezeigt === tipp) verbergen();
        else zeigen(tipp);
      });
    });
  }

  function ausstatten() {
    tipps();
    document.querySelectorAll("[data-erklaerung]").forEach(function (ziel) {
      // der Hinweis des Browsers (title) stünde sonst doppelt da
      if (ziel.hasAttribute("title")) ziel.removeAttribute("title");
      if (!ohneMaus || ziel.dataset.erklaerungFrage) return;
      ziel.dataset.erklaerungFrage = "1";
      var frage = document.createElement("button");
      frage.type = "button";
      frage.className = "erklaerung-frage";
      frage.textContent = "?";
      frage.setAttribute("aria-label", "Was passiert bei „" + ziel.textContent.trim() + "“?");
      frage.addEventListener("click", function (e) {
        e.preventDefault();
        e.stopPropagation();
        if (gezeigt === ziel) verbergen();
        else zeigen(ziel);
      });
      ziel.insertAdjacentElement("afterend", frage);
    });
  }

  if (!ohneMaus) {
    document.addEventListener("mouseover", function (e) {
      var ziel = zielVon(e);
      if (!ziel || ziel === gezeigt) return;
      window.clearTimeout(warten);
      warten = window.setTimeout(function () { zeigen(ziel); }, 250);
    });
    document.addEventListener("mouseout", function (e) {
      var ziel = zielVon(e);
      if (ziel && !ziel.contains(e.relatedTarget)) verbergen();
    });
  }
  document.addEventListener("focusin", function (e) {
    var ziel = zielVon(e);
    if (ziel && ziel.matches(":focus-visible")) zeigen(ziel);
  });
  document.addEventListener("focusout", verbergen);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") verbergen(); });
  document.addEventListener("click", function (e) {
    if (!e.target.closest || !e.target.closest(".erklaerung-frage")) verbergen();
  });
  // Beim Rollen verschwindet die Blase – aber nur, wenn der Knopf sich dabei wirklich bewegt
  // (irgendein Bereich der Seite rollt öfter von selbst ein Stück).
  window.addEventListener("scroll", function () {
    if (!gezeigt || !ort) return;
    var r = gezeigt.getBoundingClientRect();
    if (Math.abs(r.top - ort.oben) > 2 || Math.abs(r.left - ort.links) > 2) verbergen();
  }, true);

  window.erklaerungen = ausstatten;
  document.addEventListener("DOMContentLoaded", ausstatten);
  document.addEventListener("htmx:afterSettle", ausstatten);
})();

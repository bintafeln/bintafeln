// Reihenfolge in Zeilentabellen ohne Zahlen eintippen (ADR 0223): Ein <tbody data-reihenfolge>
// enthält Zeilen mit einem Zahlenfeld, dessen Name auf „reihenfolge“ endet. Mit JavaScript
// verschwindet das Zahlenfeld; an seiner Stelle sitzen ein Griff zum Ziehen (Maus oder Finger)
// und die Pfeile ↑/↓. Nach jedem Verschieben bekommen alle Zeilen neue Zahlen in der Reihenfolge
// der Seite (10, 20, 30 …) – gespeichert wird wie bisher mit dem Formular, auf Seiten mit
// data-autosave also sofort. Leere Zeilen für neue Einträge stehen am Ende und bekommen erst eine
// Zahl, wenn etwas hineingeschrieben wird. Ohne JavaScript bleibt das Zahlenfeld.
(function () {
  "use strict";

  function feld(zeile) {
    return zeile.querySelector('input[name$="reihenfolge"]');
  }

  // Neue, noch leere Zeile eines Formsets: keine Kennung und kein Text eingetragen
  function leer(zeile) {
    var kennung = zeile.querySelector('input[type="hidden"][name$="-id"]');
    if (kennung && kennung.value) return false;
    var texte = zeile.querySelectorAll('input[type="text"], input:not([type]), textarea');
    if (!texte.length) return false;
    return Array.prototype.every.call(texte, function (t) { return !t.value.trim(); });
  }

  function zeilen(koerper) {
    return Array.prototype.filter.call(koerper.rows, function (z) { return feld(z); });
  }

  function nummerieren(koerper) {
    var nr = 0;
    var geaendert = null;
    zeilen(koerper).forEach(function (z) {
      if (leer(z)) return;
      nr += 10;
      var f = feld(z);
      if (String(f.value) !== String(nr)) {
        f.value = nr;
        geaendert = f;
      }
    });
    // Ein Ereignis genügt: data-autosave schickt ohnehin das ganze Formular
    if (geaendert) geaendert.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function schieben(zeile, richtung) {
    var koerper = zeile.parentNode;
    var nachbar = richtung < 0 ? zeile.previousElementSibling : zeile.nextElementSibling;
    while (nachbar && (!feld(nachbar) || leer(nachbar))) {
      nachbar = richtung < 0 ? nachbar.previousElementSibling : nachbar.nextElementSibling;
    }
    if (!nachbar) return;
    koerper.insertBefore(zeile, richtung < 0 ? nachbar : nachbar.nextElementSibling);
    nummerieren(koerper);
  }

  function knopf(zeichen, titel, klasse) {
    var k = document.createElement("button");
    k.type = "button";
    k.className = "reihenfolge-knopf " + klasse;
    k.textContent = zeichen;
    k.title = titel;
    k.setAttribute("aria-label", titel);
    return k;
  }

  function name(zeile) {
    var t = zeile.querySelector('input[type="text"], input:not([type])');
    return (t && t.value.trim()) || "Zeile";
  }

  function ziehen(koerper, zeile, ereignis) {
    ereignis.preventDefault();
    // Auf dem Dokument lauschen: Beim Umhängen der Zeile ginge ein Pointer-Capture am Griff verloren
    var griff = document;
    zeile.classList.add("reihenfolge-zieht");
    function bewegen(e) {
      var y = e.clientY;
      var ziel = null;
      zeilen(koerper).some(function (z) {
        if (z === zeile || leer(z)) return false;
        var r = z.getBoundingClientRect();
        if (y < r.top + r.height / 2) { ziel = z; return true; }
        return false;
      });
      if (ziel) {
        if (ziel !== zeile.nextElementSibling) koerper.insertBefore(zeile, ziel);
      } else {
        var volle = zeilen(koerper).filter(function (z) { return !leer(z); });
        var letzte = volle[volle.length - 1];
        if (letzte && letzte !== zeile) koerper.insertBefore(zeile, letzte.nextElementSibling);
      }
    }
    function ende() {
      zeile.classList.remove("reihenfolge-zieht");
      griff.removeEventListener("pointermove", bewegen);
      griff.removeEventListener("pointerup", ende);
      griff.removeEventListener("pointercancel", ende);
      nummerieren(koerper);
    }
    griff.addEventListener("pointermove", bewegen);
    griff.addEventListener("pointerup", ende);
    griff.addEventListener("pointercancel", ende);
  }

  function einrichten(koerper) {
    if (koerper.dataset.reihenfolgeBereit) return;
    koerper.dataset.reihenfolgeBereit = "1";
    zeilen(koerper).forEach(function (zeile) {
      var f = feld(zeile);
      f.hidden = true;
      var leiste = document.createElement("span");
      leiste.className = "reihenfolge-leiste";
      var griff = knopf("⠿", "Zum Verschieben ziehen", "reihenfolge-griff");
      var hoch = knopf("↑", "Nach oben", "reihenfolge-hoch");
      var runter = knopf("↓", "Nach unten", "reihenfolge-runter");
      griff.addEventListener("pointerdown", function (e) {
        if (!leer(zeile)) ziehen(koerper, zeile, e);
      });
      hoch.addEventListener("click", function () {
        hoch.setAttribute("aria-label", name(zeile) + " nach oben");
        schieben(zeile, -1);
        hoch.focus();
      });
      runter.addEventListener("click", function () {
        runter.setAttribute("aria-label", name(zeile) + " nach unten");
        schieben(zeile, 1);
        runter.focus();
      });
      leiste.appendChild(griff);
      leiste.appendChild(hoch);
      leiste.appendChild(runter);
      f.parentNode.insertBefore(leiste, f);
      // Neue Zeile: sobald etwas hineingeschrieben wird, kommt sie ans Ende der Liste
      if (leer(zeile)) {
        zeile.addEventListener("input", function (e) {
          if (e.target !== f) nummerieren(koerper);
        });
      }
    });
    // Die Zahlen bleiben, bis jemand verschiebt – beim Laden wird nichts gespeichert
  }

  function alle(wurzel) {
    Array.prototype.forEach.call(
      (wurzel || document).querySelectorAll("[data-reihenfolge]"), einrichten);
  }

  document.addEventListener("DOMContentLoaded", function () { alle(); });
  document.addEventListener("htmx:afterSwap", function (e) { alle(e.target); });
}());

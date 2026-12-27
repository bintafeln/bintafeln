// Bereiche, die sich von selbst erneuern (hx-trigger="every …"), werden nur ausgetauscht, wenn
// sich wirklich etwas geändert hat. Sonst baut der Browser alle paar Sekunden denselben Inhalt
// neu auf: Die Seite blitzt, Sortier-Knöpfe und Suchfelder verschwinden kurz, Aufgeklapptes
// klappt zu. Verglichen wird die Antwort des Servers mit der vorigen – beim ersten Mal mit dem,
// was beim Laden der Seite dastand (deshalb steht dieses Skript vor allen anderen, die die Seite
// ausstatten).
(function () {
  "use strict";
  var zuletzt = {}; // je Bereich: was der Server zuletzt geliefert hat

  function gleichmachen(html) {
    var t = document.createElement("template");
    t.innerHTML = html;
    // das Prüfwort der Formulare ist bei jeder Antwort anders verpackt, der Inhalt aber gleich
    return t.innerHTML.replace(/(name="csrfmiddlewaretoken" value=")[^"]*/g, "$1").trim();
  }
  function von_selbst(el) {
    return /(^|,)\s*every\s/.test(el.getAttribute("hx-trigger") || "");
  }
  function ziel(el) {
    var wahl = el.getAttribute("hx-target");
    if (!wahl || wahl === "this") return el;
    try { return document.querySelector(wahl); } catch (e) { return null; }
  }
  function name(bereich, el) {
    return bereich.id ? "#" + bereich.id : "?" + (el.getAttribute("hx-get") || "");
  }

  // Stand beim Laden der Seite
  document.querySelectorAll("[hx-get][hx-trigger]").forEach(function (el) {
    if (!von_selbst(el) || el.hasAttribute("hx-select")) return;
    var art = el.getAttribute("hx-swap") || "innerHTML";
    var bereich = ziel(el);
    if (!bereich || /none/.test(art)) return;
    zuletzt[name(bereich, el)] = gleichmachen(/outerHTML/.test(art) ? bereich.outerHTML : bereich.innerHTML);
  });

  document.addEventListener("htmx:beforeSwap", function (e) {
    var d = e.detail || {};
    var el = d.elt, bereich = d.target;
    if (!el || !bereich || !el.getAttribute || d.isError || !d.shouldSwap) return;
    if (typeof d.serverResponse !== "string") return;
    var selbst = von_selbst(el) && !(d.requestConfig && d.requestConfig.triggeringEvent);
    var n = name(bereich, el);
    if (!selbst && !(n in zuletzt)) return;
    var neu = gleichmachen(d.serverResponse);
    if (selbst && zuletzt[n] === neu) {
      d.shouldSwap = false; // nichts Neues: stehen lassen
      return;
    }
    zuletzt[n] = neu;
  });
})();

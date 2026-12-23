// Jede Liste lässt sich sortieren und durchsuchen, ohne dass die Vorlage daran denken muss:
// Dieses Skript macht aus den Spaltenüberschriften jeder geeigneten <table class="tabelle">
// Knöpfe zum Sortieren (die Arbeit tut sortieren.js) und setzt ab zehn Zeilen ein Suchfeld
// darüber (tabellen_suche.js).
//
// Nicht angefasst wird, wo das Umordnen im Browser falsch wäre:
//   - Listen, die der Server sortiert oder in Seiten liefert (Sortier-Links im Kopf, Blättern),
//   - Formulartabellen (Eingabefelder in den Zeilen) und Listen mit eigener Reihenfolge (Griff ⠿),
//   - Tabellen mit verbundenen Zellen, Zwischenüberschriften oder Summenzeilen,
//   - alles in oder mit data-ohne-sortieren.
// Ein Suchfeld gibt es nicht, wenn die Seite schon eines hat, die Zeilen Kästchen tragen, die
// ein „alle“ ohne Rücksicht auf ausgeblendete Zeilen anhakt, oder die Tabelle in einem Bereich mit
// data-ohne-suche steht (Zahlentabellen der Statistik).
(function () {
  "use strict";

  var ZAHL = /^[-−+]?\s*(\d{1,3}(\.\d{3})+|\d+)(,\d+)?\s*(€|%|kg|km|h|Uhr|Std\.?|Min\.?|Tage?|Jahre?|x|×)?$/;
  // Monate und Wochentage stehen in ihrer eigenen Reihenfolge, nicht nach dem Alphabet
  var FOLGEN = [
    ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober",
     "november", "dezember"],
    ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"],
  ];
  var DATUM = /^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})(?:\D+(\d{1,2}):(\d{2}))?/;
  var LEER = /^[–—-]?$/;
  var SUMME = /^(summe|gesamt|insgesamt|zusammen|∑)/i;
  var SONDERZEILE = /summe|gesamt|kopf|gruppe|geschlossen|unbekannt/;
  var nummer = 0;

  function text(zelle) {
    return (zelle.textContent || "").replace(/\s+/g, " ").trim();
  }

  function geblaettert() {
    return !!document.querySelector("main .blaettern, main .blaettern-leiste, main .blaettern-nav");
  }

  function geeignet(tabelle) {
    if (tabelle.hasAttribute("data-sortierbar") || tabelle.closest("[data-ohne-sortieren]")) return false;
    if (!tabelle.tHead || tabelle.tHead.rows.length !== 1 || tabelle.tBodies.length !== 1) return false;
    var koerper = tabelle.tBodies[0];
    if (koerper.rows.length < 2) return false;
    if (koerper.hasAttribute("data-reihenfolge") || koerper.hasAttribute("data-autosave-zeilen")) return false;
    if (tabelle.tHead.querySelector(".sortieren, [colspan], [rowspan]")) return false;
    if (koerper.querySelector("[colspan], [rowspan], select, textarea, input:not([type=checkbox]):not([type=hidden]):not([type=submit])")) return false;
    var spalten = tabelle.tHead.rows[0].cells.length;
    for (var i = 0; i < koerper.rows.length; i++) {
      var zeile = koerper.rows[i];
      if (zeile.cells.length !== spalten || SONDERZEILE.test(zeile.className)) return false;
      if (SUMME.test(text(zeile.cells[0]))) return false;
    }
    return true;
  }

  // Zahl, Datum oder Text? Für Zahl und Datum bekommt jede Zelle ihren Sortierwert in data-wert.
  function art(koerper, spalte) {
    var werte = [], zahl = true, datum = true;
    Array.prototype.forEach.call(koerper.rows, function (zeile) {
      var zelle = zeile.cells[spalte];
      if (zelle.dataset.wert !== undefined) { werte.push(null); return; }
      var t = text(zelle);
      werte.push(t);
      if (LEER.test(t)) return;
      if (!ZAHL.test(t)) zahl = false;
      if (!DATUM.test(t)) datum = false;
    });
    var gefuellt = werte.filter(function (t) { return t !== null && !LEER.test(t); });
    if (!gefuellt.length) {
      // nichts zu lesen: die Vorlage hat data-wert gesetzt (dann zählt es) oder die Spalte ist leer
      return werte.some(function (t) { return t === null; }) ? "text" : "";
    }
    if (!zahl && !datum) return folge(koerper, spalte, werte) ? "zahl" : "text";
    Array.prototype.forEach.call(koerper.rows, function (zeile, i) {
      var t = werte[i];
      if (t === null) return;
      var zelle = zeile.cells[spalte];
      if (LEER.test(t)) { zelle.dataset.wert = zahl ? "0" : ""; return; }
      if (zahl) {
        zelle.dataset.wert = t.replace(/[^\d,−+-]/g, "").replace("−", "-").replace(",", ".");
      } else {
        var m = DATUM.exec(t);
        var jahr = m[3].length === 2 ? "20" + m[3] : m[3];
        zelle.dataset.wert = jahr + "-" + ("0" + m[2]).slice(-2) + "-" + ("0" + m[1]).slice(-2) +
          " " + ("0" + (m[4] || "0")).slice(-2) + ":" + (m[5] || "00");
      }
    });
    return zahl ? "zahl" : "text";
  }

  // „März 2026“, „Dienstag“: Sortierwert ist die Stelle in der Folge (mit Jahr davor)
  function folge(koerper, spalte, werte) {
    for (var f = 0; f < FOLGEN.length; f++) {
      var stellen = werte.map(function (t) {
        if (t === null) return null;
        var m = /^([a-zäöü]+)\.?(?:\s+(\d{4}))?$/i.exec(t);
        if (!m) return -1;
        var i = FOLGEN[f].indexOf(m[1].toLowerCase());
        return i < 0 ? -1 : (m[2] ? parseInt(m[2], 10) * 100 : 0) + i;
      });
      if (stellen.indexOf(-1) >= 0) continue;
      Array.prototype.forEach.call(koerper.rows, function (zeile, i) {
        if (stellen[i] !== null) zeile.cells[spalte].dataset.wert = String(stellen[i]);
      });
      return true;
    }
    return false;
  }

  function sortierbar(tabelle) {
    var koerper = tabelle.tBodies[0];
    var etwas = false;
    Array.prototype.forEach.call(tabelle.tHead.rows[0].cells, function (kopf, spalte) {
      if (kopf.classList.contains("auswahl") || kopf.classList.contains("reihenfolge-spalte")) return;
      if (!text(kopf) || kopf.querySelector("a, button, input, select")) return;
      var wie = art(koerper, spalte);
      if (!wie) return;
      var knopf = document.createElement("button");
      knopf.type = "button";
      knopf.className = "sortieren";
      knopf.setAttribute("data-sort", wie);
      // der Griff zum Ziehen der Spaltenbreite bleibt, wo er ist
      Array.prototype.slice.call(kopf.childNodes).forEach(function (kind) {
        if (kind.nodeType === 1 && kind.classList.contains("spalten-griff")) return;
        knopf.appendChild(kind);
      });
      kopf.insertBefore(knopf, kopf.firstChild);
      kopf.setAttribute("aria-sort", "none");
      etwas = true;
    });
    if (etwas) tabelle.setAttribute("data-sortierbar", "selbst");
  }

  function suchfeld(tabelle) {
    var koerper = tabelle.tBodies[0];
    if (koerper.rows.length < 10 || tabelle.closest("[data-ohne-suche]")) return;
    if (document.querySelector("main input[type=search], main input[name=q]")) return;
    if (koerper.querySelector("input[type=checkbox]") && !tabelle.tHead.querySelector("[data-alle]")) return;
    if (!tabelle.id) { nummer += 1; tabelle.id = "liste-selbst-" + nummer; }
    if (document.querySelector('[data-tabellen-suche="' + tabelle.id + '"]')) return;
    var zeile = document.createElement("p");
    zeile.className = "tabellen-suche tabellen-suche-selbst";
    var feld = document.createElement("input");
    feld.type = "search";
    feld.setAttribute("data-tabellen-suche", tabelle.id);
    feld.placeholder = "In dieser Liste suchen …";
    feld.setAttribute("aria-label", "In dieser Liste suchen");
    feld.autocomplete = "off";
    var treffer = document.createElement("span");
    treffer.className = "hinweis";
    treffer.setAttribute("data-tabellen-treffer", tabelle.id);
    treffer.hidden = true;
    zeile.appendChild(feld);
    zeile.appendChild(treffer);
    var vor = tabelle.closest(".tabelle-rahmen") || tabelle;
    vor.parentNode.insertBefore(zeile, vor);
  }

  function ausstatten() {
    if (geblaettert()) return;
    document.querySelectorAll("main table.tabelle").forEach(function (tabelle) {
      if (!geeignet(tabelle)) return;
      sortierbar(tabelle);
      suchfeld(tabelle);
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ausstatten);
  else ausstatten();
  document.addEventListener("htmx:afterSettle", ausstatten);
})();

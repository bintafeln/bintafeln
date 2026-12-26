// Eine Tabelle im Browser durchsuchen: <input type="search" data-tabellen-suche="<id der Tabelle>">.
// Die Suche blendet Zeilen nur aus – ausgeblendete behalten ihren Haken. Jedes getippte Wort muss
// irgendwo in der Zeile stehen; Groß-/Kleinschreibung und Umlaute sind egal („muller“ findet
// „Müller“, „mueller“ auch). Die Zahl der Treffer steht in [data-tabellen-treffer="<id>"].
(function () {
  "use strict";

  function einfach(text) {
    return (text || "").toLowerCase()
      .replace(/ä/g, "a").replace(/ö/g, "o").replace(/ü/g, "u").replace(/ß/g, "ss")
      .replace(/ae/g, "a").replace(/oe/g, "o").replace(/ue/g, "u")
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }

  function filtern(feld) {
    var kennung = feld.getAttribute("data-tabellen-suche");
    var tabelle = document.getElementById(kennung);
    if (!tabelle || !tabelle.tBodies.length) return;
    var woerter = einfach(feld.value).split(/\s+/).filter(Boolean);
    var anzahl = 0;
    Array.prototype.forEach.call(tabelle.tBodies[0].rows, function (zeile) {
      var text = einfach(zeile.textContent);
      var passt = woerter.every(function (w) { return text.indexOf(w) >= 0; });
      zeile.hidden = !passt;
      if (passt) anzahl += 1;
    });
    var treffer = document.querySelector('[data-tabellen-treffer="' + kennung + '"]');
    if (treffer) {
      treffer.hidden = !woerter.length;
      treffer.textContent = anzahl === 1 ? "1 Treffer" : anzahl + " Treffer";
    }
  }

  // Der Suchtext bleibt je Seite und Tabelle in diesem Browser gemerkt (wie die Sortierung)
  function name(feld) {
    return "bintafeln-suche-" + location.pathname + "-" + feld.getAttribute("data-tabellen-suche");
  }
  function merken(feld) {
    try {
      if (feld.value) localStorage.setItem(name(feld), feld.value);
      else localStorage.removeItem(name(feld));
    } catch (e) { /* ohne Speicher */ }
  }
  function gemerkt(feld) {
    try { return localStorage.getItem(name(feld)) || ""; } catch (e) { return ""; }
  }

  document.addEventListener("input", function (e) {
    if (e.target.matches && e.target.matches("input[data-tabellen-suche]")) {
      filtern(e.target);
      merken(e.target);
    }
  });
  // das „×“ im Suchfeld meldet sich in manchen Browsern nur als „search“
  document.addEventListener("search", function (e) {
    if (e.target.matches && e.target.matches("input[data-tabellen-suche]")) {
      filtern(e.target);
      merken(e.target);
    }
  });
  // Enter in der Suche schickt kein Formular ab
  document.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.matches && e.target.matches("input[data-tabellen-suche]")) {
      e.preventDefault();
    }
  });
  // nach „Zurück“ im Browser steht der alte Suchtext noch im Feld; sonst kommt der gemerkte wieder
  function herstellen() {
    document.querySelectorAll("input[data-tabellen-suche]").forEach(function (feld) {
      if (feld.dataset.sucheGemerkt) return;
      feld.dataset.sucheGemerkt = "1";
      if (!feld.value) feld.value = gemerkt(feld);
      if (feld.value) filtern(feld);
    });
  }
  // nach listen_selbst.js, das Suchfelder über lange Listen setzt
  document.addEventListener("DOMContentLoaded", function () { setTimeout(herstellen, 0); });
  document.addEventListener("htmx:afterSettle", function () { setTimeout(herstellen, 0); });
})();

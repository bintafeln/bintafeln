// Finanzbericht als Präsentation (ADR 0263): eine Folie nach der anderen, jede baut sich Schritt
// für Schritt auf (Elemente mit data-schritt). Weiter mit Pfeil rechts/unten, Leertaste, Bild ab,
// Eingabe oder Klick; zurück mit Pfeil links/oben, Bild auf oder Rücktaste; Pos1/Ende springen;
// F schaltet das Vollbild. Die Folie steht in der Adresse (#3), damit Neuladen dort bleibt.
// Auf einem Kundenmonitor (ADR 0269) oder einem anderen Bildschirm per Link (ADR 0271): Die
// steuernde Seite meldet jeden Schritt an den Server (an jedes [data-monitor-folgen]), der
// Bildschirm (body[data-folgen]) holt ihn sich alle 0,7 Sekunden ab.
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
    anMonitor();
  }

  // Folie und Schritt direkt setzen (für den Monitor)
  function setzen(folie, schritt) {
    if (folie !== nr) zeigen(folie, false);
    var liste = schritte(folien[nr]);
    gezeigt = Math.max(0, Math.min(liste.length, schritt));
    liste.forEach(function (el, i) {
      el.classList.toggle("da", i < gezeigt);
    });
  }

  // --- Steuern: jeden Schritt an den Monitor melden --------------------------------------------
  var steuer = Array.prototype.slice.call(document.querySelectorAll("[data-monitor-folgen]"));
  var gemeldet = "";

  function csrf() {
    var feld = document.querySelector(".auf-monitor input[name=csrfmiddlewaretoken]");
    return feld ? feld.value : "";
  }

  function anMonitor() {
    if (!steuer.length) return;
    var jetzt = nr + ":" + gezeigt;
    if (jetzt === gemeldet) return;
    gemeldet = jetzt;
    steuer.forEach(function (el) {
      var daten = {};
      try {
        daten = JSON.parse(el.getAttribute("data-monitor-daten") || "{}");
      } catch (fehler) { /* dann ohne Angaben */ }
      fetch(el.getAttribute("data-monitor-folgen"), {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify({ inhalt: el.getAttribute("data-monitor-inhalt"), daten: daten,
                               folie: nr, schritt: gezeigt }),
      }).catch(function () { gemeldet = ""; });  // beim nächsten Schritt erneut versuchen
    });
  }

  // Restzeit neben „Monitor zurückgeben“; ist sie um, zeigt die Seite wieder den Knopf
  Array.prototype.forEach.call(document.querySelectorAll("[data-monitor-bis]"), function (el) {
    var bis = new Date(el.getAttribute("data-monitor-bis")).getTime();
    var rest = el.querySelector(".aufmon-rest");
    function zaehlen() {
      var minuten = Math.floor((bis - Date.now()) / 60000);
      if (minuten < 0) { location.reload(); return; }
      if (rest) {
        rest.textContent = minuten >= 60
          ? Math.floor(minuten / 60) + ":" + ("0" + (minuten % 60)).slice(-2) + " h"
          : minuten + " min";
      }
    }
    setInterval(zaehlen, 20000);
  });

  function weiter() {
    var liste = schritte(folien[nr]);
    if (gezeigt < liste.length) {
      liste[gezeigt].classList.add("da");
      gezeigt += 1;
      anMonitor();
    } else if (nr < folien.length - 1) {
      zeigen(nr + 1, false);
    }
  }

  function zurueck() {
    var liste = schritte(folien[nr]);
    if (gezeigt > 0) {
      gezeigt -= 1;
      liste[gezeigt].classList.remove("da");
      anMonitor();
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

  // --- Folgen: der Monitor zeigt, was die steuernde Seite gemeldet hat --------------------------
  var folgen = document.body.getAttribute("data-folgen");

  document.addEventListener("keydown", function (e) {
    if (folgen || e.altKey || e.ctrlKey || e.metaKey) return;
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
    if (folgen || e.target.closest("a, button, select, input")) return;
    weiter();
  });
  [["fb-weiter", weiter], ["fb-zurueck", zurueck], ["fb-vollbild", vollbild]].forEach(function (k) {
    var knopf = document.getElementById(k[0]);
    if (knopf) knopf.addEventListener("click", k[1]);  // auf dem Monitor gibt es keine Leiste
  });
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
  if (folgen) {
    zeigen(0, false);
    var holen = function () {
      fetch(folgen, { cache: "no-store" }).then(function (antwort) {
        return antwort.json();
      }).then(function (d) {
        if (!d.aktiv) { location.replace(d.zurueck); return; }
        setzen(Math.max(0, Math.min(folien.length - 1, d.folie)), d.schritt);
      }).catch(function () { /* Verbindung kurz weg: beim nächsten Mal */ });
    };
    holen();
    setInterval(holen, 700);
  } else {
    ausAdresse();
    window.addEventListener("hashchange", ausAdresse);
  }
})();

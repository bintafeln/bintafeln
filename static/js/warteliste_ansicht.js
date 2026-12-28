// Warteliste: Häkchen der Liste. Oben beim Einladen steht, wie viele Anträge angehakt sind; das
// Kästchen im Tabellenkopf hakt alle an oder ab; „Nächste 10 anhaken“ nimmt die nächsten zehn
// noch nicht angehakten Zeilen der Liste dazu – ohne die, die man von Hand wieder abgewählt hat.
// Die Häkchen bleiben gemerkt (sessionStorage, also in diesem Fenster), bis eingeladen oder ein
// Status gesetzt ist: Wer zwischendurch einen Antrag öffnet und zurückkommt, findet sie wieder.
// Die Liste wird beim Filtern ausgetauscht, deshalb hängt alles am Dokument, nicht am Formular.
(function () {
  "use strict";
  var SCHLUESSEL = "bintafeln-warteliste-auswahl";
  function formular() { return document.getElementById("aktionen"); }
  function kaestchen() {
    var form = formular();
    return form ? Array.prototype.slice.call(form.querySelectorAll("input[type=checkbox][name=ids]")) : [];
  }
  function lesen() {
    try {
      var daten = JSON.parse(window.sessionStorage.getItem(SCHLUESSEL) || "{}");
      return { an: daten.an || [], ab: daten.ab || [] };
    } catch (fehler) { return { an: [], ab: [] }; }
  }
  function schreiben(daten) {
    try {
      if (daten.an.length || daten.ab.length) {
        window.sessionStorage.setItem(SCHLUESSEL, JSON.stringify(daten));
      } else {
        window.sessionStorage.removeItem(SCHLUESSEL);
      }
    } catch (fehler) { /* ohne Speicher gilt die Auswahl nur auf dieser Seite */ }
  }
  function ohne(liste, wert) { return liste.filter(function (x) { return x !== wert; }); }
  function zaehlen() {
    var anzeige = document.getElementById("warteliste-auswahl-zahl");
    if (!anzeige) return;
    var n = kaestchen().filter(function (c) { return c.checked; }).length;
    anzeige.textContent = n + " ausgewählt";
  }
  // Stand der sichtbaren Kästchen merken; „von Hand abgewählt“ nur, wenn ``hand`` das sagt
  function merken(feld, hand) {
    var daten = lesen();
    daten.an = ohne(daten.an, feld.value);
    daten.ab = ohne(daten.ab, feld.value);
    if (feld.checked) daten.an.push(feld.value);
    else if (hand) daten.ab.push(feld.value);
    schreiben(daten);
  }
  function herstellen() {
    var daten = lesen();
    kaestchen().forEach(function (c) { if (daten.an.indexOf(c.value) >= 0) c.checked = true; });
    zaehlen();
  }
  document.addEventListener("change", function (ereignis) {
    var feld = ereignis.target;
    if (feld.id === "warteliste-alle") {
      if (feld.checked) {
        kaestchen().forEach(function (c) { c.checked = true; merken(c, false); });
      } else {
        kaestchen().forEach(function (c) { c.checked = false; });
        schreiben({ an: [], ab: [] });  // alles abgewählt: von vorn
      }
    } else if (feld.name === "ids" && feld.type === "checkbox" && feld.closest("#aktionen")) {
      merken(feld, true);
    }
    zaehlen();
  });
  document.addEventListener("click", function (ereignis) {
    var knopf = ereignis.target.closest("[data-naechste-anhaken]");
    if (!knopf) return;
    var zahl = parseInt(knopf.getAttribute("data-naechste-anhaken"), 10) || 10;
    var ab = lesen().ab;
    kaestchen().some(function (c) {
      if (c.checked || ab.indexOf(c.value) >= 0) return false;
      c.checked = true;
      merken(c, false);
      return --zahl === 0;
    });
    zaehlen();
  });
  // Eingeladen wird erst auf der Vorschau („Jetzt senden“, data-auswahl-vergessen); alles andere,
  // was das Formular der Liste abschickt (Status setzen …), erledigt die Auswahl gleich.
  document.addEventListener("submit", function (ereignis) {
    var form = ereignis.target;
    var knopf = ereignis.submitter;
    if (form.hasAttribute("data-auswahl-vergessen") && !(knopf && knopf.hasAttribute("data-auswahl-behalten"))) {
      schreiben({ an: [], ab: [] });
    } else if (form.id === "aktionen" && !(knopf && knopf.classList.contains("einladen-knopf"))) {
      schreiben({ an: [], ab: [] });
    }
  });
  document.addEventListener("htmx:afterSwap", herstellen);
  window.addEventListener("pageshow", herstellen);
  herstellen();
})();

// Merkt am Konto, ob die Kapazitätsübersicht der Warteliste auf- oder zugeklappt ist.
// Der Aufklapper <details data-ansicht-url="…"> schickt beim Umschalten still (POST,
// kapazitaet_zu=0/1) an diese Adresse; der CSRF-Token wird aus einem Formular der Seite gelesen.
// Ohne JavaScript bleibt der serverseitig gerenderte Zustand erhalten, nur das Merken entfällt.
(function () {
  "use strict";
  var auf = document.querySelector("details.kapazitaet-karte[data-ansicht-url]");
  if (!auf) return;
  var token = document.querySelector("input[name=csrfmiddlewaretoken]");
  auf.addEventListener("toggle", function () {
    if (!token) return;
    var daten = new FormData();
    daten.append("csrfmiddlewaretoken", token.value);
    daten.append("kapazitaet_zu", auf.open ? "0" : "1");
    fetch(auf.dataset.ansichtUrl, { method: "POST", body: daten, credentials: "same-origin" });
  });
})();

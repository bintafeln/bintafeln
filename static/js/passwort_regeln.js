// Passwort-Bedingungen unter dem Feld: Jede wird grün, sobald das Getippte sie erfüllt
// (Liste aus apps/konten/passwort_regeln.py). Gerechnet wird nur hier im Browser, das Passwort geht
// dabei nirgendwohin; verbindlich prüft der Server beim Speichern – nach denselben Regeln.
(function () {
  "use strict";
  function zeichen(text) { return Array.from(text); } // zählt wie der Server (auch Emojis als eines)

  // Wie UserAttributeSimilarityValidator von Django (SequenceMatcher.quick_ratio)
  function gemeinsam(a, b) {
    var vorrat = {};
    b.forEach(function (z) { vorrat[z] = (vorrat[z] || 0) + 1; });
    var treffer = a.filter(function (z) { return vorrat[z] > 0 && vorrat[z]--; }).length;
    return (2 * treffer) / (a.length + b.length);
  }
  function aehnlich(passwort, angaben, grenze) {
    var p = zeichen(passwort.toLowerCase());
    return angaben.some(function (angabe) {
      var klein = angabe.toLowerCase();
      return klein.split(/[^\p{L}\p{N}_]+/u).concat(klein).some(function (teil) {
        var t = zeichen(teil);
        if (!t.length || (p.length >= 10 * t.length && t.length < (grenze / 2) * p.length)) return false;
        return gemeinsam(p, t) >= grenze;
      });
    });
  }

  function verbinden(liste) {
    var feld = document.getElementById(liste.dataset.passwortRegeln);
    if (!feld) return;
    var quelle = liste.dataset.daten && document.getElementById(liste.dataset.daten);
    var daten = quelle ? JSON.parse(quelle.textContent) : {};
    var haeufige = new Set(daten.haeufige || []);
    var andere = (liste.dataset.angabenAus || "").split(" ").map(function (id) {
      return id && document.getElementById(id);
    }).filter(Boolean);
    var punkte = Array.from(liste.querySelectorAll("[data-regel]"));

    function erfuellt(punkt, wert) {
      switch (punkt.dataset.regel) {
        case "laenge": return zeichen(wert).length >= Number(punkt.dataset.min);
        case "nicht-nur-zahlen": return !/^\p{Nd}+$/u.test(wert);
        case "leerzeichen": return !/\s/.test(wert);
        case "aehnlich":
          return !aehnlich(wert, (daten.angaben || []).concat(
            andere.map(function (f) { return f.value; })), daten.grenze);
        case "haeufig": return !haeufige.has(wert.toLowerCase());
        case "gleich": return wert === document.getElementById(punkt.dataset.mit).value;
        default: return false; // kennt nur der Server
      }
    }
    function pruefen() {
      var wert = feld.value;
      var einfach = true; // „häufig“ steht zuletzt und gilt erst, wenn Länge und Zeichen stimmen
      punkte.forEach(function (punkt) {
        var art = punkt.dataset.regel;
        var gut = wert !== "" && erfuellt(punkt, wert) && (art !== "haeufig" || einfach);
        if (art === "laenge" || art === "nicht-nur-zahlen" || art === "leerzeichen") einfach = einfach && gut;
        punkt.classList.toggle("erfuellt", gut);
        punkt.querySelector("[data-stand]").textContent = gut ? " – erfüllt" : "";
        if (art === "laenge") {
          punkt.querySelector("[data-rest]").textContent = wert && !gut
            ? " (noch " + (Number(punkt.dataset.min) - zeichen(wert).length) + ")" : "";
        }
      });
    }
    var felder = [feld].concat(andere);
    punkte.forEach(function (p) {
      if (p.dataset.mit) felder.push(document.getElementById(p.dataset.mit));
    });
    felder.forEach(function (f) {
      f.addEventListener("input", pruefen);
      f.addEventListener("change", pruefen); // Passwort-Manager
    });
    pruefen();
  }
  document.querySelectorAll("[data-passwort-regeln]").forEach(verbinden);
})();

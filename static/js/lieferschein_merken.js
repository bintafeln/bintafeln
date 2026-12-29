// Lieferschein (Modul Touren): Was eingetragen ist, merkt sich das Gerät für diese Station an
// diesem Tag, bis der Lieferschein abgeschickt ist. Wer zwischendurch zurück zur Tour geht, die
// Seite neu lädt oder die App schließt, muss nichts neu eintragen. Die Unterschrift wird nicht
// gemerkt. Das Skript schreibt nur mit – es fasst weder den Fokus noch das Rollen der Seite an.
(function () {
  "use strict";
  var formular = document.querySelector("form[data-lieferschein-merken]");
  if (!formular) return;
  var VOR = "bintafeln-lieferschein-";
  var tag = formular.getAttribute("data-tag") || "";
  var schluessel = VOR + tag + "-" + formular.getAttribute("data-lieferschein-merken");

  function felder() {
    return formular.querySelectorAll(
      'input[name^="menge_"], select[name^="einheit_"], textarea[name="anmerkung"], input[name="art"]'
    );
  }
  function lesen() {
    try {
      // Reste früherer Tage wegräumen
      for (var i = window.localStorage.length - 1; i >= 0; i--) {
        var name = window.localStorage.key(i);
        if (name && name.indexOf(VOR) === 0 && name.indexOf(VOR + tag + "-") !== 0) {
          window.localStorage.removeItem(name);
        }
      }
      return JSON.parse(window.localStorage.getItem(schluessel) || "null");
    } catch (e) { return null; }
  }
  function schreiben(gesendet) {
    var werte = {};
    felder().forEach(function (f) {
      if (f.type === "radio") { if (f.checked) werte[f.name] = f.value; } else werte[f.name] = f.value;
    });
    try {
      window.localStorage.setItem(schluessel, JSON.stringify({ werte: werte, gesendet: !!gesendet }));
    } catch (e) { /* privat: dann eben neu eintragen */ }
  }
  function vergessen() {
    try { window.localStorage.removeItem(schluessel); } catch (e) { /* nichts zu tun */ }
  }

  var alt = lesen();
  var fehler = formular.hasAttribute("data-fehler");
  if (alt && alt.gesendet && !fehler) {
    // Der letzte Lieferschein ist angekommen: Der nächste beginnt leer.
    vergessen();
  } else if (alt && alt.werte && !fehler) {
    var gefuellt = false;
    felder().forEach(function (f) {
      var wert = alt.werte[f.name];
      if (wert === undefined) return;
      if (f.type === "radio") { f.checked = f.value === wert; return; }
      if (f.tagName === "SELECT") {
        for (var i = 0; i < f.options.length; i++) if (f.options[i].value === wert) f.value = wert;
        return;
      }
      if (f.value === "" && wert !== "") { f.value = wert; gefuellt = true; }
    });
    var hinweis = document.getElementById("lieferschein-gemerkt");
    if (hinweis && gefuellt) hinweis.hidden = false;
  }
  if (fehler) schreiben(false);

  formular.addEventListener("input", function () { schreiben(false); });
  formular.addEventListener("change", function () { schreiben(false); });
  formular.addEventListener("submit", function () { schreiben(true); });

  var leeren = document.getElementById("lieferschein-leeren");
  if (leeren) {
    leeren.addEventListener("click", function () {
      felder().forEach(function (f) {
        if (f.type === "radio") f.checked = f.defaultChecked;
        else if (f.tagName === "SELECT") f.selectedIndex = 0;
        else f.value = "";
      });
      vergessen();
      document.getElementById("lieferschein-gemerkt").hidden = true;
    });
  }
})();

// Anmerkung der Fahrer auf der Seite einer Station (Modul Touren): speichert von selbst, kurz
// nachdem getippt wurde und beim Verlassen des Feldes – ohne Knopf. Die erste Antwort nennt die
// Nummer der neuen Anmerkung; weiteres Tippen ändert dieselbe, legt also keine zweite an.
(function () {
  "use strict";
  var formular = document.querySelector("form[data-anmerkung-speichern]");
  if (!formular || !window.fetch) return;
  var feld = formular.querySelector("textarea");
  var nummer = formular.querySelector("input[name=pk]");
  var stand = formular.querySelector("[data-anmerkung-stand]");
  var knopf = formular.querySelector("[data-anmerkung-knopf]");
  if (knopf) knopf.hidden = true;
  var uhr = null, laeuft = false, nochmal = false, zuletzt = "";

  function zeigen(text, fehler) {
    if (!stand) return;
    stand.textContent = text;
    stand.classList.toggle("fehler", !!fehler);
  }

  function speichern(zumSchluss) {
    window.clearTimeout(uhr);
    var text = feld.value.trim();
    if (!text || text === zuletzt) return;
    if (laeuft) { nochmal = true; return; }
    laeuft = true;
    zeigen("Speichert …");
    window.fetch(formular.action, {
      method: "POST",
      body: new FormData(formular),
      headers: { "X-Requested-With": "fetch" },
      credentials: "same-origin",
      keepalive: !!zumSchluss,
    }).then(function (antwort) {
      if (!antwort.ok) throw new Error(antwort.status);
      return antwort.json();
    }).then(function (daten) {
      nummer.value = daten.pk;
      zuletzt = text;
      zeigen("✓ gespeichert");
    }).catch(function () {
      zeigen("Nicht gespeichert – bitte die Verbindung prüfen und noch einmal ins Feld tippen.", true);
    }).then(function () {
      laeuft = false;
      if (nochmal) { nochmal = false; speichern(); }
    });
  }

  feld.addEventListener("input", function () {
    zeigen("");
    window.clearTimeout(uhr);
    uhr = window.setTimeout(speichern, 1500);
  });
  feld.addEventListener("blur", function () { speichern(); });
  window.addEventListener("pagehide", function () { speichern(true); });
  formular.addEventListener("submit", function (ereignis) { ereignis.preventDefault(); speichern(); });
})();

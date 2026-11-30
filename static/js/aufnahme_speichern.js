// Aufnahme-Assistent: Jede Änderung wird sofort zwischengespeichert, nicht erst mit „Weiter“.
// Das Formular geht dafür im Hintergrund mit „_zwischen“ an den Server; der merkt sich, was
// gültig ist. Wer „Zurück“ oder einen früheren Schritt anklickt, verliert so nichts: Vor dem
// Wechsel wird noch einmal gespeichert. Der letzte Schritt („Aufnehmen“) speichert nur per Knopf.
(function () {
  "use strict";
  var formular = document.querySelector("form[data-zwischenspeichern]");
  if (!formular) return;
  var marke = document.getElementById("aufnahme-gespeichert");
  var wartet = null;
  var kette = Promise.resolve();

  function zeigen() {
    if (!marke) return;
    marke.style.display = "";
    clearTimeout(zeigen.uhr);
    zeigen.uhr = setTimeout(function () { marke.style.display = "none"; }, 1500);
  }

  function speichern() {
    clearTimeout(wartet);
    wartet = null;
    var daten = new FormData(formular);
    daten.append("_zwischen", "1");
    kette = kette.then(function () {
      return fetch(window.location.href, {
        method: "POST", body: daten, credentials: "same-origin",
        headers: { "X-Requested-With": "XMLHttpRequest" }
      }).then(function (antwort) { return antwort.ok ? antwort.json() : {}; })
        .then(function (ergebnis) { if (ergebnis.gespeichert) zeigen(); })
        .catch(function () { /* ohne Netz bleibt „Weiter“ der Weg */ });
    });
    return kette;
  }

  function bald(ms) {
    clearTimeout(wartet);
    wartet = setTimeout(speichern, ms);
  }

  // Häkchen, Auswahl und Datum sofort; getippter Text kurz nach der letzten Taste
  formular.addEventListener("change", function () { bald(50); });
  formular.addEventListener("input", function (e) {
    var art = e.target.type;
    if (art === "text" || art === "search" || art === "email" || art === "tel" ||
        e.target.tagName === "TEXTAREA") bald(700);
  });
  // Felder außerhalb des Formulars, die über form="…" dazugehören
  document.querySelectorAll('[form="' + formular.id + '"]').forEach(function (feld) {
    if (feld.type !== "submit") feld.addEventListener("change", function () { bald(50); });
  });

  // Zurück und die Schritte oben: erst speichern, dann wechseln
  document.querySelectorAll(".aufnahme-leiste a[href]").forEach(function (verweis) {
    if (/Abbrechen/.test(verweis.textContent)) return;
    verweis.addEventListener("click", function (e) {
      e.preventDefault();
      speichern().then(function () { window.location.href = verweis.href; });
    });
  });
  // „Weiter“ wartet nicht auf ein Zwischenspeichern, das gerade unterwegs ist
  formular.addEventListener("submit", function () { clearTimeout(wartet); });
})();

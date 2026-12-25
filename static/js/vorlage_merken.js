// Auswahlmenü für eine Serienbrief-Vorlage: Die Wahl wird schon beim Wählen fürs Konto gemerkt –
// nicht erst, wenn der Knopf daneben gedrückt wird (apps/serienbriefe/merken.py).
// <select data-vorlage-merken="<Adresse>" data-ort="<Stelle>">
(function () {
  "use strict";

  function csrf() {
    try {
      return JSON.parse(document.body.getAttribute("hx-headers") || "{}")["X-CSRFToken"] || "";
    } catch (e) {
      return "";
    }
  }

  document.addEventListener("change", function (e) {
    var feld = e.target;
    if (!feld || !feld.matches || !feld.matches("select[data-vorlage-merken]")) return;
    var daten = new URLSearchParams();
    daten.set("ort", feld.dataset.ort || "");
    daten.set("vorlage", feld.value);
    fetch(feld.dataset.vorlageMerken, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
      body: daten,
    }).catch(function () {});
  });
})();

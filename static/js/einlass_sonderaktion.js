/* Einlass: Rückfrage, wenn eine laufende Sonderaktion nicht abgehakt ist (apps/ausgabe/
   sonderaktionen.py). Das Fenster kommt vom Server im Formular der Abholung und öffnet sich hier.
   „Doch, bekommen“ trägt Abholung und Sonderaktion ein; „ohne Sonderaktion“ erst nach dem Haken.
   Wer das Fenster ohne Entscheidung schließt, landet beim Kunden, und ein roter Pfeil blinkt an
   der Sonderaktion. Ein zweites „Abholung eintragen“ fragt wieder – eingetragen wird erst nach
   einer Entscheidung im Fenster. */
(function () {
  "use strict";

  function pfeilZeigen() {
    var karten = document.querySelectorAll("#einlass .sonderaktion");
    var erste = null;
    karten.forEach(function (k) {
      if (!k.querySelector(".sonderaktion-pfeil")) return;
      k.classList.add("sonderaktion-zeigen");
      erste = erste || k;
    });
    if (erste) erste.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function oeffnen() {
    var dialog = document.getElementById("sonderaktion-frage");
    if (!dialog || dialog.open || dialog.dataset.gezeigt) return;
    dialog.dataset.gezeigt = "1";
    var nein = dialog.querySelector("[data-sonderaktion-nein]");
    var weiter = dialog.querySelector("[data-sonderaktion-weiter]");
    nein.addEventListener("change", function () { weiter.disabled = !nein.checked; });
    dialog.querySelector("[data-sonderaktion-zurueck]").addEventListener("click", function () {
      dialog.close();
    });
    // Geschlossen ohne Absenden (Zurück, Escape): Haken weg, Pfeil an der Sonderaktion
    dialog.addEventListener("close", function () {
      if (dialog.dataset.gesendet) return;
      nein.checked = false;
      weiter.disabled = true;
      pfeilZeigen();
    });
    dialog.closest("form").addEventListener("submit", function () {
      dialog.dataset.gesendet = "1";
    });
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  document.addEventListener("DOMContentLoaded", oeffnen);
  document.body.addEventListener("htmx:afterSettle", oeffnen);
})();

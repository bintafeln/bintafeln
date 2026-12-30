// Lieferschein (Modul Touren): Das Unterschriftsfeld und der Knopf zum Abschicken erscheinen erst
// nach „Jetzt unterschreiben“. Solange Mengen getippt werden, liegt unter den Feldern also kein
// Feld, das die Seite festhält, bei einer Berührung die Tastatur schließt oder einen Strich
// zeichnet. Das Skript rollt die Seite nicht: Der Bereich erscheint dort, wo der Knopf stand.
// Nach einem Fehler (z. B. Unterschrift fehlt) ist der Bereich gleich offen.
(function () {
  "use strict";
  var knopf = document.getElementById("unterschrift-oeffnen");
  var bereich = document.getElementById("unterschrift-bereich");
  if (!knopf || !bereich) return;

  function oeffnen() {
    var aktiv = document.activeElement;
    if (aktiv && aktiv !== document.body && aktiv.blur) aktiv.blur(); // Tastatur zu
    bereich.hidden = false;
    knopf.hidden = true;
    // das Feld hat jetzt eine Breite: unterschrift_feld.js passt seine Zeichenfläche daran an
    window.dispatchEvent(new Event("resize"));
  }

  knopf.addEventListener("click", oeffnen);
  var formular = knopf.closest("form");
  if (formular && formular.hasAttribute("data-fehler")) oeffnen();
})();

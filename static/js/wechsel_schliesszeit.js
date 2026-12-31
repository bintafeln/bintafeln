// Wechsel in eine Kundengruppe, deren Ausgabestelle gerade geschlossen hat: „Wechsel ab“ springt
// auf den letzten Tag der Schließzeit, und ein Hinweis sagt, warum. Wer das Datum selbst ändert,
// behält seine Eingabe. Formular: data-schliesszeit="<id des Datumsfelds>" data-heute="JJJJ-MM-TT",
// die Auswahl der Gruppe (Option oder Radio) trägt data-zu-bis und data-zu-name, der Hinweis
// steht in [data-schliesszeit-hinweis].
(function () {
  "use strict";
  function deutsch(iso) {
    var t = iso.split("-");
    return t.length === 3 ? t[2] + "." + t[1] + "." + t[0] : iso;
  }
  Array.prototype.forEach.call(document.querySelectorAll("form[data-schliesszeit]"), function (form) {
    var hinweis = form.querySelector("[data-schliesszeit-hinweis]");
    var benannt = form.querySelector('[name="ab"]');
    if (!benannt) return;
    var selbst = false; // die Person hat das Datum selbst geändert
    var gesetzt = "";   // das Datum, das dieses Skript eingetragen hat
    var ich = false;

    function setzen(iso) {
      // datum.js macht aus dem Datumsfeld ein Textfeld (TT.MM.JJJJ) mit der bisherigen id
      var sichtbar = document.getElementById(form.getAttribute("data-schliesszeit")) || benannt;
      ich = true;
      if (sichtbar !== benannt && sichtbar.type !== "date") {
        sichtbar.value = deutsch(iso);
        sichtbar.dispatchEvent(new Event("change", { bubbles: true }));
      }
      benannt.value = iso;
      ich = false;
      gesetzt = iso;
    }
    function gewaehlt() {
      var feld = form.querySelector('select[name="gruppe"]');
      if (feld) return feld.options[feld.selectedIndex] || null;
      return form.querySelector('input[name="gruppe"]:checked');
    }
    function pruefen() {
      var wahl = gewaehlt();
      var bis = wahl ? wahl.getAttribute("data-zu-bis") : "";
      if (bis) {
        if (!selbst && benannt.value < bis) setzen(bis);
      } else if (!selbst && gesetzt && benannt.value === gesetzt) {
        setzen(form.getAttribute("data-heute")); // andere Gruppe ohne Schließzeit: wieder heute
        gesetzt = "";
      }
      if (!hinweis) return;
      hinweis.hidden = !bis;
      if (bis) {
        hinweis.textContent = "„" + (wahl.getAttribute("data-zu-name") || "Die Ausgabestelle") +
          "“ hat bis zum " + deutsch(bis) + " geschlossen." +
          (benannt.value === bis ? " „Wechsel ab“ steht deshalb auf diesem Tag – Sie können das Datum ändern."
            : benannt.value < bis ? " Der Wechsel würde schon vorher gelten." : "");
      }
    }
    form.addEventListener("change", function (e) {
      var ziel = e.target;
      if (ziel.name === "gruppe") { pruefen(); return; }
      if (!ich && (ziel === benannt || ziel.id === form.getAttribute("data-schliesszeit"))) {
        selbst = true;
        pruefen();
      }
    });
    pruefen();
  });
})();

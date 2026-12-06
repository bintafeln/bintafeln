// Vorschläge unter einem Textfeld (z. B. „Spender“): Die Liste lädt htmx in den Behälter
// [data-vorschlaege="<id des Feldes>"]. Klick oder Enter übernimmt einen Vorschlag ins Feld,
// ↑/↓ wählen, Esc oder Klick daneben schließt. Frei tippen bleibt immer möglich.
// Mit data-vorschlaege-pk="<id>" merkt sich ein verstecktes Feld die gewählte Adresse (data-pk),
// data-vorschlaege-zusatz="<id>" zeigt darunter deren Zusatz (data-zusatz); Weitertippen
// verwirft beides.
(function () {
  "use strict";

  function behaelter(feld) {
    return feld && document.querySelector('[data-vorschlaege="' + feld.id + '"]');
  }

  function knoepfe(box) {
    return Array.prototype.slice.call(box.querySelectorAll("button[data-wert]"));
  }

  function schliessen(box) {
    if (box) {
      box.innerHTML = "";
    }
  }

  function merken(box, pk, zusatz) {
    var versteckt = document.getElementById(box.dataset.vorschlaegePk || "");
    if (versteckt) {
      versteckt.value = pk;
    }
    var anzeige = document.getElementById(box.dataset.vorschlaegeZusatz || "");
    if (anzeige) {
      var text = anzeige.querySelector("span") || anzeige;
      text.textContent = zusatz;
      anzeige.hidden = !pk;
    }
  }

  function uebernehmen(box, knopf) {
    var feld = document.getElementById(box.dataset.vorschlaege);
    feld.value = knopf.dataset.wert;
    merken(box, knopf.dataset.pk || "", knopf.dataset.zusatz || "");
    schliessen(box);
    feld.dispatchEvent(new Event("change", { bubbles: true }));
    feld.focus();
  }

  document.addEventListener("click", function (e) {
    var knopf = e.target.closest("[data-vorschlaege] button[data-wert]");
    if (knopf) {
      e.preventDefault();
      uebernehmen(knopf.closest("[data-vorschlaege]"), knopf);
      return;
    }
    document.querySelectorAll("[data-vorschlaege]").forEach(function (box) {
      var feld = document.getElementById(box.dataset.vorschlaege);
      if (feld !== e.target && !box.contains(e.target)) {
        schliessen(box);
      }
    });
  });

  // Wer nach der Auswahl weitertippt, meint jemand anderen: Auswahl verwerfen
  document.addEventListener("input", function (e) {
    var box = behaelter(e.target);
    if (box) {
      merken(box, "", "");
    }
  });

  document.addEventListener("keydown", function (e) {
    var feld = e.target;
    var box = behaelter(feld);
    if (!box) {
      return;
    }
    var liste = knoepfe(box);
    if (e.key === "Escape") {
      schliessen(box);
      return;
    }
    if (!liste.length) {
      return;
    }
    var aktiv = liste.findIndex(function (k) { return k.classList.contains("aktiv"); });
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      var neu = e.key === "ArrowDown" ? aktiv + 1 : aktiv - 1;
      neu = (neu + liste.length) % liste.length;
      liste.forEach(function (k, i) { k.classList.toggle("aktiv", i === neu); });
      liste[neu].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter" && aktiv >= 0) {
      e.preventDefault();
      uebernehmen(box, liste[aktiv]);
    }
  });
})();

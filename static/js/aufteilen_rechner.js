// Einen Betrag auf mehrere Zeilen aufteilen (z. B. Personen zuordnen, ADR 0201): rechnet beim
// Tippen mit. Unter der Tabelle steht, wie viel schon zugeordnet ist und was noch fehlt; den
// fehlenden Betrag trägt das Skript in die letzte Zeile ein, in der etwas gewählt ist, solange dort
// niemand selbst etwas getippt hat (Feld mit data-auto). Jede Maske, die aufteilt, schließt sich so an:
// <form data-aufteilen data-gesamt="-123.45">, je Zeile ein Auswahlfeld mit data-aufteilen-wer und
// ein Betragsfeld mit data-aufteilen-betrag, die Anzeige als <p class="aufteilen-rechner" hidden>.
(function () {
  "use strict";

  function lesen(text) {
    text = (text || "").replace(/[\s€]/g, "");
    if (!text) return null;
    if (text.indexOf(",") >= 0) text = text.replace(/\./g, "").replace(",", ".");
    var zahl = Number(text);
    return isFinite(zahl) ? Math.round(zahl * 100) : NaN;
  }

  function zeigen(cent) {
    var text = (Math.abs(cent) / 100).toFixed(2).replace(".", ",");
    return text.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  function zeilen(form) {
    return Array.prototype.map.call(form.querySelectorAll("tbody tr"), function (tr) {
      return { wer: tr.querySelector("[data-aufteilen-wer]"),
               betrag: tr.querySelector("[data-aufteilen-betrag]") };
    }).filter(function (z) { return z.wer && z.betrag; });
  }

  function rechnen(form) {
    var gesamt = Math.abs(Math.round(Number(form.dataset.gesamt) * 100));
    var alle = zeilen(form);
    // die Zeile für den Rest: die letzte mit Auswahl, deren Betrag leer oder vom Skript ist
    var rest = null;
    alle.forEach(function (z) {
      if (z.wer.value && (z.betrag.hasAttribute("data-auto") || !z.betrag.value.trim())) rest = z;
    });
    if (!rest && alle.length && alle[0].betrag.hasAttribute("data-auto") && !alle[0].wer.value) {
      rest = alle[0]; // noch niemand gewählt: der ganze Betrag bleibt oben stehen
    }
    var summe = 0, fehler = false;
    alle.forEach(function (z) {
      if (z === rest) return;
      // ein vom Skript eingetragener Betrag ohne Auswahl fällt weg; mit Auswahl zählt er wie getippt
      if (z.betrag.hasAttribute("data-auto") && !z.wer.value) {
        z.betrag.value = ""; z.betrag.removeAttribute("data-auto");
      }
      var c = lesen(z.betrag.value);
      if (c === null) return;
      if (isNaN(c)) { fehler = true; return; }
      summe += Math.abs(c);
    });
    if (rest) {
      var offen = gesamt - summe;
      rest.betrag.value = offen > 0 ? zeigen(offen) : "";
      if (offen > 0) rest.betrag.setAttribute("data-auto", ""); else rest.betrag.removeAttribute("data-auto");
      summe += Math.max(offen, 0);
    }
    var anzeige = form.querySelector(".aufteilen-rechner");
    if (!anzeige) return;
    anzeige.hidden = false;
    var differenz = gesamt - summe;
    anzeige.classList.toggle("fehler", fehler || differenz !== 0);
    anzeige.textContent = fehler ? "Ein Betrag ist keine Zahl."
      : "Zugeordnet " + zeigen(summe) + " € von " + zeigen(gesamt) + " € – " +
        (differenz === 0 ? "stimmt." : differenz > 0 ? "es fehlen noch " + zeigen(differenz) + " €."
          : zeigen(differenz) + " € zu viel.");
  }

  function einrichten(form) {
    form.addEventListener("input", function (e) {
      // wer selbst einen Betrag tippt, dem schreibt das Skript dort nichts mehr hinein
      if (e.target.hasAttribute("data-aufteilen-betrag")) e.target.removeAttribute("data-auto");
      rechnen(form);
    });
    form.addEventListener("change", function () { rechnen(form); });
    rechnen(form);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-aufteilen]").forEach(einrichten);
  });
}());

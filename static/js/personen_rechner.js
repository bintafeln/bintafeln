// Personen zuordnen (ADR 0201): rechnet beim Tippen mit. Unter der Tabelle steht, wie viel schon
// zugeordnet ist und was noch fehlt; den fehlenden Betrag trägt das Skript in die letzte Zeile mit
// gewählter Person ein, solange dort niemand selbst etwas getippt hat (Feld mit data-auto).
// Formular: <form data-personen-rechner data-gesamt="-123.45">, Zeilen mit select[name^=person_]
// und input[name^=betrag_].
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
      return { person: tr.querySelector('select[name^="person_"]'),
               betrag: tr.querySelector('input[name^="betrag_"]') };
    }).filter(function (z) { return z.person && z.betrag; });
  }

  function rechnen(form) {
    var gesamt = Math.abs(Math.round(Number(form.dataset.gesamt) * 100));
    var alle = zeilen(form);
    // die Zeile für den Rest: die letzte mit Person, deren Betrag leer oder vom Skript ist
    var rest = null;
    alle.forEach(function (z) {
      if (z.person.value && (z.betrag.hasAttribute("data-auto") || !z.betrag.value.trim())) rest = z;
    });
    if (!rest && alle.length && alle[0].betrag.hasAttribute("data-auto") && !alle[0].person.value) {
      rest = alle[0]; // noch niemand gewählt: der ganze Betrag bleibt oben stehen
    }
    var summe = 0, fehler = false;
    alle.forEach(function (z) {
      if (z === rest) return;
      // ein vom Skript eingetragener Betrag ohne Person fällt weg; mit Person zählt er wie getippt
      if (z.betrag.hasAttribute("data-auto") && !z.person.value) {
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
    var anzeige = form.querySelector(".personen-rechner");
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
      if (e.target.name && e.target.name.indexOf("betrag_") === 0) e.target.removeAttribute("data-auto");
      rechnen(form);
    });
    form.addEventListener("change", function () { rechnen(form); });
    rechnen(form);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-personen-rechner]").forEach(einrichten);
  });
}());

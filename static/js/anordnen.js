// Kacheln und Abschnitte einer Seite je Person anordnen (ADR 0225): Ein Behälter mit
// data-anordnen="<Adresse>" enthält Einträge mit data-anordnen-id; jeder hat einen Griff
// .anordnen-griff. Ziehen am Griff (Maus oder Finger) oder Pfeiltasten auf dem Griff verschieben
// den Eintrag; danach geht die neue Reihenfolge an die Adresse (apps/core/views_anordnung.py).
// Ohne JavaScript bleibt die Seite, wie sie ist – die Griffe sind dann ausgeblendet.
(function () {
  "use strict";

  function csrf() {
    var t = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (t) return t.value;
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  function eintraege(behaelter) {
    return Array.prototype.filter.call(behaelter.children, function (e) {
      return e.hasAttribute("data-anordnen-id");
    });
  }

  function stand(behaelter) {
    return eintraege(behaelter).map(function (e) { return e.dataset.anordnenId; }).join(",");
  }

  function speichern(behaelter) {
    var jetzt = stand(behaelter);
    if (behaelter.dataset.anordnenStand === jetzt) return;
    behaelter.dataset.anordnenStand = jetzt;
    var daten = new FormData();
    eintraege(behaelter).forEach(function (e) { daten.append("id", e.dataset.anordnenId); });
    fetch(behaelter.dataset.anordnen, {
      method: "POST", body: daten, credentials: "same-origin",
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
    }).catch(function () { behaelter.dataset.anordnenStand = ""; });
  }

  // Den gezogenen Eintrag an die Stelle des Eintrags unter dem Zeiger setzen (auch im Raster)
  function ziehen(behaelter, eintrag, ereignis) {
    ereignis.preventDefault();
    eintrag.classList.add("anordnen-zieht");
    function bewegen(e) {
      var unter = document.elementFromPoint(e.clientX, e.clientY);
      var ziel = unter && unter.closest("[data-anordnen-id]");
      if (!ziel || ziel === eintrag || ziel.parentNode !== behaelter) return;
      var alle = eintraege(behaelter);
      if (alle.indexOf(ziel) < alle.indexOf(eintrag)) behaelter.insertBefore(eintrag, ziel);
      else behaelter.insertBefore(eintrag, ziel.nextSibling);
    }
    function ende() {
      eintrag.classList.remove("anordnen-zieht");
      document.removeEventListener("pointermove", bewegen);
      document.removeEventListener("pointerup", ende);
      document.removeEventListener("pointercancel", ende);
      speichern(behaelter);
    }
    document.addEventListener("pointermove", bewegen);
    document.addEventListener("pointerup", ende);
    document.addEventListener("pointercancel", ende);
  }

  function schieben(behaelter, eintrag, richtung) {
    var alle = eintraege(behaelter);
    var nr = alle.indexOf(eintrag) + richtung;
    if (nr < 0 || nr >= alle.length) return;
    behaelter.insertBefore(eintrag, richtung < 0 ? alle[nr] : alle[nr].nextSibling);
    speichern(behaelter);
  }

  function behaelterVon(griff) {
    var eintrag = griff.closest("[data-anordnen-id]");
    var behaelter = eintrag && eintrag.parentNode;
    return behaelter && behaelter.hasAttribute("data-anordnen") ? [behaelter, eintrag] : null;
  }

  // Auf dem Dokument lauschen: Abschnitte, die htmx austauscht (Legende), behalten ihren Griff
  document.addEventListener("pointerdown", function (e) {
    var griff = e.target.closest && e.target.closest(".anordnen-griff");
    var paar = griff && behaelterVon(griff);
    if (paar) ziehen(paar[0], paar[1], e);
  });
  document.addEventListener("keydown", function (e) {
    var griff = e.target.closest && e.target.closest(".anordnen-griff");
    var paar = griff && behaelterVon(griff);
    if (!paar) return;
    var richtung = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[e.key];
    if (!richtung) return;
    e.preventDefault();
    schieben(paar[0], paar[1], richtung);
    griff.focus();
  });

  function einrichten() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-anordnen]"), function (b) {
      b.classList.add("anordnen-an");
      b.dataset.anordnenStand = stand(b);
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", einrichten);
  else einrichten();
})();

// Modul Gebäude: Seite „… anordnen“ (ADR 0220). Überschriften und Gruppen verschieben, benennen,
// Breite wählen; Kacheln innerhalb einer Gruppe und zwischen Gruppen verschieben – mit Maus oder
// Finger (Pointer-Events, damit es auch auf iPad und Handy geht), mit Pfeilen oder über „In
// Gruppe …“. Nach jeder Änderung geht die ganze Anordnung als JSON an den Server.
(function () {
  "use strict";

  var bereich = document.getElementById("anordnen");
  if (!bereich) return;
  var stand = document.getElementById("anordnen-stand");

  function csrf() {
    var feld = document.querySelector("input[name=csrfmiddlewaretoken]");
    return feld ? feld.value : "";
  }

  function abschnitte() {
    return Array.prototype.slice.call(bereich.querySelectorAll(":scope > .abschnitt-bearbeiten"));
  }

  function gruppen() {
    return abschnitte().filter(function (a) { return a.querySelector(".anordnen-liste"); });
  }

  function titel(a) {
    var feld = a.querySelector(".abschnitt-titel");
    if (feld) return feld.value.trim() || "(ohne Titel)";
    var fest = a.querySelector(".abschnitt-leiste strong");
    return fest ? fest.textContent : "";
  }

  function anordnung() {
    return abschnitte().map(function (a) {
      var feld = a.querySelector(".abschnitt-titel");
      var breite = a.querySelector(".abschnitt-breite");
      return {
        id: a.dataset.pk ? parseInt(a.dataset.pk, 10) : null,
        titel: feld ? feld.value : "",
        breite: breite ? breite.value : "voll",
        geraete: Array.prototype.map.call(a.querySelectorAll(".anordnen-kachel"), function (k) {
          return parseInt(k.dataset.pk, 10);
        }),
      };
    });
  }

  function speichern() {
    if (stand) stand.textContent = "wird gespeichert …";
    bereich.dataset.speichert = "1";
    return fetch(bereich.dataset.speichernUrl, {
      method: "POST",
      headers: { "X-CSRFToken": csrf(), "Content-Type": "application/json" },
      body: JSON.stringify(anordnung()),
      credentials: "same-origin",
    }).then(function (antwort) {
      delete bereich.dataset.speichert;
      if (!antwort.ok) throw new Error(antwort.status);
      bereich.dataset.gespeichert = String(Date.now());
      if (stand) stand.textContent = "gespeichert";
    }).catch(function () {
      delete bereich.dataset.speichert;
      if (stand) stand.textContent = "";
      alert("Die Anordnung ließ sich nicht speichern. Bitte die Seite neu laden.");
    });
  }

  // „In Gruppe …“: Auswahl aller Gruppen (außer der eigenen) in jeder Kachel
  function auswahlFuellen() {
    var alle = gruppen();
    bereich.querySelectorAll(".anordnen-gruppe").forEach(function (wahl) {
      var eigene = wahl.closest(".abschnitt-bearbeiten");
      while (wahl.options.length > 1) wahl.remove(1);
      alle.forEach(function (g, i) {
        if (g === eigene) return;
        var o = document.createElement("option");
        o.value = String(i);
        o.textContent = titel(g);
        wahl.appendChild(o);
      });
      wahl.value = "";
    });
  }

  function verschoben() {
    auswahlFuellen();
    speichern();
  }

  bereich.addEventListener("click", function (e) {
    var b = e.target.closest(".anordnen-pfeil");
    if (!b) return;
    var el = b.dataset.block ? b.closest(".abschnitt-bearbeiten") : b.closest(".anordnen-kachel");
    var richtung = b.dataset.block || b.dataset.kachel;
    var eltern = el.parentNode;
    if (richtung === "vor" && el.previousElementSibling) {
      eltern.insertBefore(el, el.previousElementSibling);
    } else if (richtung === "zurueck" && el.nextElementSibling) {
      eltern.insertBefore(el.nextElementSibling, el);
    } else {
      return;
    }
    b.focus();
    verschoben();
  });

  bereich.addEventListener("change", function (e) {
    var t = e.target;
    if (t.classList.contains("anordnen-gruppe")) {
      if (t.value === "") return;
      var ziel = gruppen()[parseInt(t.value, 10)];
      if (ziel) ziel.querySelector(".anordnen-liste").appendChild(t.closest(".anordnen-kachel"));
      verschoben();
    } else if (t.classList.contains("abschnitt-breite")) {
      var a = t.closest(".abschnitt-bearbeiten");
      a.className = a.className.replace(/\bbreite--\S+/, "breite--" + t.value);
      speichern();
    } else if (t.classList.contains("abschnitt-titel")) {
      verschoben();
    }
  });
  // Enter im Titel speichert, statt das Formular „Neu“ abzuschicken
  bereich.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.classList.contains("abschnitt-titel")) {
      e.preventDefault();
      e.target.blur();
    }
  });

  // Ziehen – auch in eine andere Gruppe
  var gezogen = null;
  bereich.addEventListener("pointerdown", function (e) {
    if (e.button > 0 || e.target.closest("button, select, input")) return;
    var k = e.target.closest(".anordnen-kachel");
    if (!k) return;
    gezogen = { k: k, liste: k.parentNode, vorher: k.nextElementSibling };
    k.classList.add("wird-gezogen");
    k.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  bereich.addEventListener("pointermove", function (e) {
    if (!gezogen) return;
    var unter = document.elementFromPoint(e.clientX, e.clientY);
    if (!unter) return;
    var ziel = unter.closest(".anordnen-kachel");
    if (ziel && ziel !== gezogen.k) {
      var r = ziel.getBoundingClientRect();
      var davor = e.clientX < r.left + r.width / 2;
      ziel.parentNode.insertBefore(gezogen.k, davor ? ziel : ziel.nextElementSibling);
      return;
    }
    // über einer (leeren) Gruppe: ans Ende dieser Gruppe
    var gruppe = !ziel && unter.closest(".abschnitt-bearbeiten");
    var liste = gruppe && gruppe.querySelector(".anordnen-liste");
    if (liste && gezogen.k.parentNode !== liste) liste.appendChild(gezogen.k);
  });
  function loslassen() {
    if (!gezogen) return;
    var g = gezogen;
    gezogen = null;
    g.k.classList.remove("wird-gezogen");
    if (g.k.parentNode !== g.liste || g.k.nextElementSibling !== g.vorher) verschoben();
  }
  bereich.addEventListener("pointerup", loslassen);
  bereich.addEventListener("pointercancel", loslassen);

  auswahlFuellen();
})();

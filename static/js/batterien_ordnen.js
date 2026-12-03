// Batterien (Modul Gebäude): Reihenfolge der Kacheln ändern. Mit „Reihenfolge ändern“ lassen
// sich die Kacheln eines Raums mit Maus oder Finger an eine andere Stelle ziehen oder mit den
// Pfeilen verschieben; jede Änderung wird sofort gespeichert. Gezogen wird mit Pointer-Events
// statt HTML-Drag-and-Drop, damit es auch auf iPad und Handy geht. Während des Ordnens lädt sich
// die Seite nicht neu (Bedingung im hx-trigger von #gebaeude-batterien).
(function () {
  "use strict";

  var knopf = document.getElementById("batterien-ordnen-knopf");
  var bereich = document.getElementById("gebaeude-batterien");
  if (!knopf || !bereich) return;
  var hinweis = document.getElementById("batterien-ordnen-hinweis");
  var textOrdnen = knopf.textContent;

  function csrf() {
    var feld = document.querySelector("input[name=csrfmiddlewaretoken]");
    return feld ? feld.value : "";
  }

  function speichern(liste) {
    var daten = new URLSearchParams();
    liste.querySelectorAll(":scope > .batterie").forEach(function (li) {
      daten.append("geraet", li.dataset.pk);
    });
    bereich.dataset.speichert = "1";
    return fetch(bereich.dataset.ordnenUrl, {
      method: "POST",
      headers: { "X-CSRFToken": csrf() },
      body: daten,
      credentials: "same-origin",
    }).then(function (antwort) {
      delete bereich.dataset.speichert;
      if (!antwort.ok) throw new Error(antwort.status);
      bereich.dataset.gespeichert = String(Date.now());
    }).catch(function () {
      delete bereich.dataset.speichert;
      alert("Die Reihenfolge ließ sich nicht speichern. Bitte die Seite neu laden.");
    });
  }

  function pfeil(zeichen, titel, richtung) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "batterie-pfeil";
    b.textContent = zeichen;
    b.title = titel;
    b.setAttribute("aria-label", titel);
    b.dataset.richtung = richtung;
    return b;
  }

  function ausstatten() {
    bereich.querySelectorAll(".batterie").forEach(function (li) {
      if (li.querySelector(".batterie-griff")) return;
      var name = (li.querySelector(".batterie-name") || {}).textContent || "";
      var leiste = document.createElement("span");
      leiste.className = "batterie-griff";
      leiste.appendChild(pfeil("↑", name + " nach vorn", "vor"));
      leiste.appendChild(pfeil("↓", name + " nach hinten", "zurueck"));
      li.appendChild(leiste);
    });
  }

  function umschalten(an) {
    bereich.classList.toggle("ordnen", an);
    knopf.setAttribute("aria-pressed", an ? "true" : "false");
    knopf.textContent = an ? knopf.dataset.textFertig : textOrdnen;
    if (hinweis) hinweis.hidden = !an;
    if (an) ausstatten();
    else if (window.htmx) {
      // neuesten Stand holen (die Werte können sich inzwischen geändert haben)
      window.htmx.ajax("GET", bereich.getAttribute("hx-get"), { target: bereich, swap: "innerHTML" });
    }
  }
  knopf.addEventListener("click", function () {
    umschalten(!bereich.classList.contains("ordnen"));
  });

  // Pfeile
  bereich.addEventListener("click", function (e) {
    var b = e.target.closest(".batterie-pfeil");
    if (!b || !bereich.classList.contains("ordnen")) return;
    var li = b.closest(".batterie");
    var liste = li.parentNode;
    if (b.dataset.richtung === "vor" && li.previousElementSibling) {
      liste.insertBefore(li, li.previousElementSibling);
    } else if (b.dataset.richtung === "zurueck" && li.nextElementSibling) {
      liste.insertBefore(li.nextElementSibling, li);
    } else {
      return;
    }
    b.focus();
    speichern(liste);
  });

  // Ziehen
  var gezogen = null;
  bereich.addEventListener("pointerdown", function (e) {
    if (!bereich.classList.contains("ordnen") || e.button > 0) return;
    if (e.target.closest(".batterie-pfeil")) return;
    var li = e.target.closest(".batterie");
    if (!li) return;
    gezogen = { li: li, liste: li.parentNode, vorher: li.nextElementSibling };
    li.classList.add("wird-gezogen");
    li.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  bereich.addEventListener("pointermove", function (e) {
    if (!gezogen) return;
    var unter = document.elementFromPoint(e.clientX, e.clientY);
    var ziel = unter && unter.closest(".batterie");
    if (!ziel || ziel === gezogen.li || ziel.parentNode !== gezogen.liste) return;
    var r = ziel.getBoundingClientRect();
    // In der Kachelreihe: links der Mitte davor, rechts dahinter
    var davor = e.clientX < r.left + r.width / 2;
    gezogen.liste.insertBefore(gezogen.li, davor ? ziel : ziel.nextElementSibling);
  });
  function loslassen() {
    if (!gezogen) return;
    var g = gezogen;
    gezogen = null;
    g.li.classList.remove("wird-gezogen");
    if (g.li.nextElementSibling !== g.vorher) speichern(g.liste);
  }
  bereich.addEventListener("pointerup", loslassen);
  bereich.addEventListener("pointercancel", loslassen);
})();

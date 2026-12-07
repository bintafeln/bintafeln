/* Kalender (ADR 0250): einen Termin in Monat oder Woche auf einen anderen Tag ziehen.
   Uhrzeit und Dauer bleiben; gespeichert wird sofort (bei CalDAV zuerst auf dem Server),
   danach lädt die Seite neu. Nur Termine mit data-verschieben (keine Serien, nur in Kalendern,
   in die man einträgt) lassen sich ziehen; Ziele sind die Tage mit data-tag.
   Doppelklick auf einen Tag (nicht auf einen Termin) öffnet „Neuer Termin“ für diesen Tag –
   nur wo der Behälter data-termin-neu trägt (wer eintragen darf). */
(function () {
  "use strict";

  function csrf() {
    var t = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (t) return t.value;
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  var gezogen = null;

  function ziel(e) {
    var tag = e.target.closest ? e.target.closest("[data-kalender-ziehen] [data-tag]") : null;
    return gezogen && tag ? tag : null;
  }

  function aufraeumen() {
    document.querySelectorAll(".kal-ziel").forEach(function (t) { t.classList.remove("kal-ziel"); });
    if (gezogen) gezogen.classList.remove("kal-gezogen");
  }

  document.addEventListener("dragstart", function (e) {
    var termin = e.target.closest ? e.target.closest("[data-verschieben]") : null;
    if (!termin) return;
    gezogen = termin;
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", termin.dataset.verschieben);
    termin.classList.add("kal-gezogen");
  });

  document.addEventListener("dragend", function () {
    aufraeumen();
    gezogen = null;
  });

  document.addEventListener("dragover", function (e) {
    var tag = ziel(e);
    if (!tag) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (!tag.classList.contains("kal-ziel")) {
      aufraeumen();
      gezogen.classList.add("kal-gezogen");
      tag.classList.add("kal-ziel");
    }
  });

  document.addEventListener("drop", function (e) {
    var tag = ziel(e);
    if (!tag) return;
    e.preventDefault();
    var termin = gezogen;
    var von = termin.closest("[data-tag]");
    aufraeumen();
    gezogen = null;
    if (von && von.dataset.tag === tag.dataset.tag) return;
    tag.appendChild(termin); // gleich dort zeigen, bis die Seite neu geladen ist
    termin.classList.add("kal-wird-gespeichert");
    fetch(termin.dataset.verschieben, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
      body: new URLSearchParams({ tag: tag.dataset.tag }),
    }).then(function (antwort) {
      if (antwort.ok) {
        window.location.reload();
        return null;
      }
      return antwort.text().then(function (text) {
        window.alert(text || "Der Termin ließ sich nicht verschieben.");
        window.location.reload();
      });
    }).catch(function () {
      window.alert("Keine Verbindung – der Termin wurde nicht verschoben.");
      window.location.reload();
    });
  });

  document.addEventListener("dblclick", function (e) {
    if (!e.target.closest) return;
    var behaelter = e.target.closest("[data-termin-neu]");
    if (!behaelter || e.target.closest("a, button, input, .kal-termin, .kal-tageseintrag")) return;
    var tag = e.target.closest("[data-tag]");
    if (!tag || !behaelter.contains(tag) && tag !== behaelter) return;
    window.location.href = behaelter.dataset.terminNeu + "?tag=" + encodeURIComponent(tag.dataset.tag);
  });
})();

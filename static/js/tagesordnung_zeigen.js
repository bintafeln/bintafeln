// Tagesordnung in der Versammlung (ADR 0287): Pfeiltasten und Leertaste steuern (nur, wer steuern
// darf), der Stand wird alle paar Sekunden nachgeladen – so folgen der Kundenmonitor, ein anderer
// Bildschirm und jedes weitere Gerät, auf dem die Seite offen ist. Auf einem Bildschirm ohne
// Anmeldung (body[data-folgen]) endet die Seite, sobald er zurückgegeben wurde.
(function () {
  "use strict";
  var liste = document.getElementById("to-liste");
  if (!liste) return;
  var folgen = document.body.getAttribute("data-folgen");

  function klick(id) {
    var knopf = document.getElementById(id);
    if (knopf) knopf.click();
  }

  function vollbild() {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (document.documentElement.requestFullscreen) document.documentElement.requestFullscreen();
  }

  document.addEventListener("keydown", function (e) {
    if (folgen || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.target.closest && e.target.closest("input, select, textarea")) return;
    if (e.key === "ArrowRight" || e.key === "PageDown" || e.key === " ") {
      e.preventDefault();
      klick("to-weiter");
    } else if (e.key === "ArrowLeft" || e.key === "PageUp") {
      e.preventDefault();
      klick("to-zurueck");
    } else if (e.key === "Escape") {
      klick("to-zu");
    } else if (e.key === "f" || e.key === "F") {
      vollbild();
    }
  });
  var knopf = document.getElementById("to-vollbild");
  if (knopf) knopf.addEventListener("click", vollbild);

  // Die ganze Tagesordnung gehört auf einen Bildschirm: Die Schrift der Liste wird so weit
  // verkleinert, bis nichts mehr unten herausragt (höchstens bis KLEINSTE – darunter liest es im
  // Saal niemand mehr, dann rollt die Seite zum laufenden Punkt).
  var KLEINSTE = 0.4;
  function einpassen() {
    var ol = liste.querySelector(".to-liste");
    if (!ol) return;
    var leiste = document.querySelector(".fb-leiste");
    var platz = window.innerHeight - (leiste ? leiste.offsetHeight : 0) - 4;
    function unten() { return liste.getBoundingClientRect().bottom + window.scrollY; }
    var mass = 1;
    ol.style.setProperty("--to-mass", "1");
    while (mass > KLEINSTE && unten() > platz) {
      mass = Math.max(KLEINSTE, mass - 0.03);
      ol.style.setProperty("--to-mass", mass.toFixed(2));
    }
    document.body.classList.toggle("to-passt", unten() <= platz);
  }

  function zumAktuellen() {
    einpassen();
    if (document.body.classList.contains("to-passt")) { window.scrollTo(0, 0); return; }
    var aktuell = liste.querySelector(".to-aktuell");
    if (aktuell && aktuell.scrollIntoView) aktuell.scrollIntoView({ block: "center" });
  }
  zumAktuellen();
  window.addEventListener("load", zumAktuellen); // Schrift und Logo sind dann da
  window.addEventListener("resize", zumAktuellen);

  // Ein Video auf einem Bildschirm ohne Bedienung startet von selbst – erlaubt der Browser den
  // Ton nicht ohne Antippen, dann stumm.
  function abspielen() {
    var video = folgen ? liste.querySelector("video") : null;
    if (!video) return;
    var start = video.play();
    if (start && start.catch) {
      start.catch(function () {
        video.muted = true;
        video.play().catch(function () {});
      });
    }
  }
  abspielen();

  function nachladen() {
    fetch(location.href, { cache: "no-store", credentials: "same-origin" }).then(function (antwort) {
      return antwort.ok ? antwort.text() : null;
    }).then(function (html) {
      if (!html) return;
      var neu = new DOMParser().parseFromString(html, "text/html").getElementById("to-liste");
      if (neu && neu.innerHTML !== liste.innerHTML) {
        // Hier steuert jemand: Die Leiste unten gehört zum Stand, also die ganze Seite neu laden
        if (!folgen && Boolean(neu.querySelector(".to-gezeigt")) !== Boolean(liste.querySelector(".to-gezeigt"))) {
          location.reload();
          return;
        }
        liste.innerHTML = neu.innerHTML;
        zumAktuellen();
        abspielen();
      }
    }).catch(function () {});
  }

  function ende() {
    fetch(folgen, { cache: "no-store" }).then(function (antwort) {
      return antwort.json();
    }).then(function (d) {
      if (!d.aktiv) location.replace(d.zurueck);
    }).catch(function () {});
  }

  window.setInterval(function () {
    nachladen();
    if (folgen) ende();
  }, 3000);
})();

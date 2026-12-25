// Große Dateien in Stücken hochladen (ADR 0288): <form data-hochladen-stuecke> mit einem Dateifeld
// „stueck“. Jedes Stück ist eine eigene, kurze Anfrage – so begrenzen weder der Arbeitsspeicher noch
// die Zeitgrenze einer Anfrage die Größe. Ohne Skript geht das Formular als ein Stück ab.
(function () {
  "use strict";
  var STUECK = 4 * 1024 * 1024;

  function kennung() {
    var feld = new Uint8Array(16);
    window.crypto.getRandomValues(feld);
    return Array.prototype.map.call(feld, function (b) {
      return ("0" + b.toString(16)).slice(-2);
    }).join("");
  }

  document.querySelectorAll("form[data-hochladen-stuecke]").forEach(function (form) {
    var balken = form.querySelector("progress");
    var stand = form.querySelector(".hochladen-stand");
    var knopf = form.querySelector("button[type=submit]");

    form.addEventListener("submit", function (e) {
      var feld = form.querySelector("input[type=file]");
      var datei = feld && feld.files && feld.files[0];
      if (!datei || !window.fetch || !window.crypto || !datei.slice) return; // gewöhnlich absenden
      e.preventDefault();
      var id = kennung();
      var titel = (form.querySelector("[name=titel]") || {}).value || "";
      var token = form.querySelector("[name=csrfmiddlewaretoken]").value;
      knopf.disabled = true;
      if (balken) balken.hidden = false;

      function fehler(text) {
        knopf.disabled = false;
        if (balken) balken.hidden = true;
        if (stand) stand.textContent = text || "Das Hochladen ist fehlgeschlagen. Bitte noch einmal versuchen.";
      }

      function senden(ab) {
        var ende = Math.min(ab + STUECK, datei.size);
        var daten = new FormData();
        daten.append("csrfmiddlewaretoken", token);
        daten.append("kennung", id);
        daten.append("ab", String(ab));
        daten.append("letztes", ende >= datei.size ? "1" : "0");
        daten.append("name", datei.name);
        daten.append("typ", datei.type);
        daten.append("titel", titel);
        daten.append("stueck", datei.slice(ab, ende), datei.name);
        fetch(form.action, {
          method: "POST", body: daten, credentials: "same-origin",
          headers: { "X-Requested-With": "XMLHttpRequest" },
        }).then(function (antwort) {
          return antwort.json().then(function (d) {
            return { ok: antwort.ok, d: d };
          });
        }).then(function (e2) {
          if (!e2.ok) return fehler(e2.d.fehler);
          var anteil = Math.round((ende / Math.max(datei.size, 1)) * 100);
          if (balken) balken.value = anteil;
          if (stand) stand.textContent = anteil + " %";
          if (e2.d.fertig) location.assign(e2.d.weiter);
          else senden(ende);
        }).catch(function () {
          fehler("");
        });
      }
      senden(0);
    });
  });
})();

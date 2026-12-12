// Rechnungen lesen: Die Seite liest von selbst weiter, bis alle gelesen sind (ADR 0273).
// Das Lesen geht in Portionen, weil die Texterkennung Sekunden je Seite braucht; statt nach
// jeder Portion „Weiterlesen“ zu klicken, schickt die Seite das Formular selbst ab.
(function () {
  "use strict";
  var form = document.querySelector("form[data-von-selbst]");
  if (!form) return;
  var knopf = form.querySelector("button[type=submit]");
  var hinweis = form.querySelector("[data-lesen-stand]");
  window.setTimeout(function () {
    if (hinweis) hinweis.hidden = false;
    if (knopf) {
      form.requestSubmit(knopf);
      knopf.disabled = true;
    } else {
      form.submit();
    }
  }, 400);
})();

// Bereiche zum Auf- und Zuklappen (<details data-merken="name">): Das Gerät merkt sich, ob der
// Bereich offen oder zu ist, und stellt das beim nächsten Aufruf der Seite wieder her.
(function () {
  "use strict";
  function schluessel(d) { return "bintafeln-klappe-" + d.getAttribute("data-merken"); }
  function einrichten(d) {
    var stand = null;
    try { stand = localStorage.getItem(schluessel(d)); } catch (e) { /* kein Speicher: bleibt wie geliefert */ }
    if (stand === "zu") d.open = false;
    if (stand === "auf") d.open = true;
    d.addEventListener("toggle", function () {
      try { localStorage.setItem(schluessel(d), d.open ? "auf" : "zu"); } catch (e) { /* dann eben nicht */ }
    });
  }
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("details[data-merken]").forEach(einrichten);
  });
})();

// Seiten für unterwegs (Lieferschein, Tour): Formulare mit data-ohne-enter schickt die Eingabetaste
// nicht ab und springt nirgendwohin (Zeilenumbruch im Anmerkungsfeld bleibt).
// Mehr tut dieses Skript bewusst nicht: Frühere Fassungen haben die Seite beim Tippen zurückgeholt
// oder festgestellt (position: fixed). Auf dem iPad hat genau das geblitzt, die Seite springen
// lassen und Felder am Seitenende unter der Tastatur versteckt. Das Rollen gehört dem Gerät.
(function () {
  "use strict";
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
    if (!e.target.form || !e.target.form.hasAttribute("data-ohne-enter")) return;
    e.preventDefault();
  }, true);
})();

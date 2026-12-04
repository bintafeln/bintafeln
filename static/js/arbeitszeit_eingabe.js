// Arbeitszeit am Arbeitsort (ADR 0239): Tasten, Maus und Tippen auf dem Bildschirm zählen als
// Tätigkeit. Höchstens einmal je Minute geht eine kurze Meldung an den Server; kommt die Ruhezeit
// lang keine, stempelt bintafeln „Gehen“ zur Zeit der letzten Eingabe – ohne Abmelden.
(function () {
  "use strict";
  var skript = document.currentScript;
  var adresse = skript && skript.dataset.adresse;
  if (!adresse) return;
  var ABSTAND = 60 * 1000;
  // Der Seitenaufruf selbst zählt schon; die erste Meldung kommt frühestens nach einer Minute.
  var zuletzt = Date.now();

  function csrf() {
    var t = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (t) return t.value;
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  function melden() {
    if (document.visibilityState === "hidden") return;
    var jetzt = Date.now();
    if (jetzt - zuletzt < ABSTAND) return;
    zuletzt = jetzt;
    fetch(adresse, {
      method: "POST",
      credentials: "same-origin",
      keepalive: true,
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
    }).catch(function () {});
  }

  ["keydown", "pointerdown", "pointermove", "wheel", "touchstart", "scroll", "input"].forEach(
    function (art) {
      window.addEventListener(art, melden, { capture: true, passive: true });
    }
  );
})();

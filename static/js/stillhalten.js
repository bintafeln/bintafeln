// Seiten für unterwegs (Lieferschein, Tour): Beim Tippen bleibt die Seite stehen. Manche Handys und
// Tablets schieben die Seite nach ein paar Zeichen von selbst woandershin (z. B. wenn über der
// Tastatur die Vorschlagszeile erscheint). Rollt die Seite kurz nach einem getippten Zeichen,
// ohne dass jemand gewischt hat, kommt sie an die alte Stelle zurück – solange das Feld dort
// sichtbar bleibt. Selbst schieben geht jederzeit.
(function () {
  "use strict";
  var NACH_TIPPEN = 1500;  // ms nach einem Zeichen gilt Rollen als „von selbst“
  var NACH_WISCHEN = 800;  // ms nach Wischen/Rad gilt Rollen als gewollt
  var stand = null, getippt = 0, gewischt = 0;

  function eingabe(el) {
    return el && (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" &&
      !/^(checkbox|radio|button|submit|hidden|range|color|file)$/.test(el.type)));
  }
  function sichtbarBei(feld, y) {
    var kasten = feld.getBoundingClientRect();
    var oben = kasten.top + window.scrollY - y;
    var hoehe = window.visualViewport ? window.visualViewport.height : window.innerHeight;
    return oben >= 0 && oben + kasten.height <= hoehe;
  }

  ["touchstart", "touchmove", "wheel", "keydown"].forEach(function (art) {
    window.addEventListener(art, function (e) {
      if (art === "keydown" && !/^(PageUp|PageDown|Home|End|ArrowUp|ArrowDown|Tab| )$/.test(e.key)) return;
      gewischt = Date.now();
    }, { passive: true, capture: true });
  });
  document.addEventListener("input", function (e) {
    if (!eingabe(e.target)) return;
    if (stand === null || Date.now() - getippt > NACH_TIPPEN) stand = window.scrollY;
    getippt = Date.now();
  }, true);
  document.addEventListener("focusin", function () { stand = null; }, true);
  window.addEventListener("scroll", function () {
    var feld = document.activeElement;
    var jetzt = Date.now();
    if (stand === null || !eingabe(feld)) return;
    if (jetzt - getippt > NACH_TIPPEN) { stand = null; return; }
    if (jetzt - gewischt < NACH_WISCHEN) { stand = window.scrollY; return; }
    if (Math.abs(window.scrollY - stand) < 2) return;
    if (sichtbarBei(feld, stand)) window.scrollTo(0, stand);
    else stand = window.scrollY;
  }, { passive: true });
})();

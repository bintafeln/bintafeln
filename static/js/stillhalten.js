// Seiten für unterwegs (Lieferschein, Tour): Die Seite bleibt stehen, solange man in ein Feld tippt
// oder unterschreibt. Manche Handys und Tablets schieben die Seite beim Tippen von selbst woandershin
// (z. B. ganz nach unten zur Unterschrift, wenn über der Tastatur die Vorschlagszeile erscheint);
// auf dem iPhone verschiebt Safari dabei oft nur den sichtbaren Ausschnitt. Jedes Rollen, das nicht
// vom eigenen Finger (Wischen, Mausrad, Bildtasten) kommt, wird sofort zurückgenommen – egal wie
// lange nach dem letzten Zeichen. Zwei Dinge überlässt das Skript dem Gerät, weil die Seite sonst
// zwischen beiden hin- und herspringt:
//   - Würde die Tastatur das Feld an der alten Stelle verdecken, zeigt das Gerät es selbst; die
//     Stelle, die es wählt, gilt dann als die gemerkte.
//   - Holt das Gerät die Seite immer wieder weg (länger als KAMPF_HOECHSTENS am Stück), gibt das
//     Skript für dieses Feld nach – bis ein anderes Feld angetippt wird.
// Formulare mit data-ohne-enter: die Eingabetaste schickt nichts ab und springt nirgendwohin
// (Zeilenumbruch im Anmerkungsfeld bleibt).
(function () {
  "use strict";
  var NACH_WISCHEN = 700;  // ms nach Wischen/Rad/Taste gilt Rollen als gewollt
  var NACH_ANTIPPEN = 450; // ms nach dem Antippen eines verdeckten Felds darf der Browser es zeigen
  var KAMPF_PAUSE = 400;   // ms ohne Zurückholen: das Gerät hat nachgegeben
  var KAMPF_HOECHSTENS = 700; // ms Zurückholen am Stück, dann gibt das Skript für dieses Feld nach
  var vv = window.visualViewport || null;
  var oben = null;         // gemerkte Oberkante des Sichtbaren (Seitenkoordinaten)
  var frei = 0;            // bis zu diesem Zeitpunkt gilt Rollen als gewollt
  var zeichnet = false;    // Finger/Stift auf dem Unterschriftsfeld
  var nachZeichnen = 0;
  var kampfSeit = 0;       // Beginn des Zurückholens am Stück
  var zuletztGeholt = 0;
  var nachgegeben = null;  // Feld, bei dem das Gerät gewonnen hat

  function eingabe(el) {
    return !!el && (el.tagName === "TEXTAREA" || el.tagName === "SELECT" || (el.tagName === "INPUT" &&
      !/^(checkbox|radio|button|submit|hidden|range|color|file|reset|image)$/.test(el.type)));
  }
  function sichtOben() { return vv ? vv.pageTop : window.scrollY; }
  function sichtHoehe() { return vv ? vv.height : window.innerHeight; }
  function aktiv() {
    return zeichnet || Date.now() < nachZeichnen || eingabe(document.activeElement);
  }
  function merken() { oben = sichtOben(); }

  // Ist das Feld an der gemerkten Stelle ganz zu sehen? Sonst muss das Gerät es zeigen dürfen.
  function feldSichtbar() {
    var feld = document.activeElement;
    if (zeichnet || Date.now() < nachZeichnen || !eingabe(feld)) return true;
    var kasten = feld.getBoundingClientRect();
    var feldOben = kasten.top + window.scrollY;
    return feldOben >= oben && feldOben + kasten.height <= oben + sichtHoehe();
  }

  function pruefen() {
    if (oben === null || !aktiv()) { oben = null; return; }
    if (Date.now() < frei || !feldSichtbar()) { merken(); return; }
    var d = oben - sichtOben();
    if (Math.abs(d) < 2) return;
    var jetzt = Date.now();
    if (jetzt - zuletztGeholt > KAMPF_PAUSE) kampfSeit = jetzt;
    zuletztGeholt = jetzt;
    if (jetzt - kampfSeit > KAMPF_HOECHSTENS) {
      // das Gerät holt die Seite immer wieder weg: nachgeben statt hin- und herspringen
      nachgegeben = document.activeElement;
      oben = null;
      return;
    }
    window.scrollBy(0, d);
  }
  function spaeterPruefen() {
    pruefen();
    // manche Browser rollen weich weiter: kurz danach noch einmal nachsehen
    setTimeout(pruefen, 60);
    setTimeout(pruefen, 250);
  }

  ["touchmove", "wheel", "keydown"].forEach(function (art) {
    window.addEventListener(art, function (e) {
      if (art === "keydown" && !/^(PageUp|PageDown|Home|End|ArrowUp|ArrowDown|Tab| )$/.test(e.key)) return;
      if (art === "keydown" && e.key === " " && eingabe(e.target)) return;
      if (art === "touchmove" && zeichnet) return;  // Unterschreiben ist kein Wischen
      frei = Date.now() + NACH_WISCHEN;
    }, { passive: true, capture: true });
  });

  document.addEventListener("focusin", function (e) {
    if (!eingabe(e.target) || e.target === nachgegeben) return;
    nachgegeben = null;
    kampfSeit = zuletztGeholt = 0;
    if (oben === null) merken();
    // Feld an der jetzigen Stelle sichtbar: nichts darf rollen. Verdeckt: das Gerät zeigt es.
    frei = 0;
  }, true);
  document.addEventListener("focusout", function () {
    // Wechsel in ein anderes Feld: focusin folgt gleich; sonst nach dem Schließen der Tastatur lösen
    setTimeout(function () { if (!aktiv()) oben = null; }, NACH_ANTIPPEN);
  }, true);

  // Unterschreiben: währenddessen und kurz danach bleibt die Seite, wo sie ist – auch wenn die
  // Tastatur dabei zugeht
  document.addEventListener("pointerdown", function (e) {
    if (!e.target.closest || !e.target.closest("canvas[data-unterschrift]")) return;
    zeichnet = true;
    nachgegeben = null;
    kampfSeit = zuletztGeholt = 0;
    if (oben === null) merken();
    frei = 0;
  }, true);
  function zeichnenEnde() {
    if (!zeichnet) return;
    zeichnet = false;
    nachZeichnen = Date.now() + 800;
  }
  document.addEventListener("pointerup", zeichnenEnde, true);
  document.addEventListener("pointercancel", zeichnenEnde, true);

  // Wurde schon ins Feld getippt, bevor dieses Skript geladen war (langsame Verbindung), gab es
  // für uns kein focusin: die jetzige Stelle merken, sonst bliebe die Seite nie stehen.
  if (eingabe(document.activeElement)) merken();

  window.addEventListener("scroll", spaeterPruefen, { passive: true });
  if (vv) {
    vv.addEventListener("scroll", spaeterPruefen);
    vv.addEventListener("resize", spaeterPruefen);
  }
  window.addEventListener("resize", spaeterPruefen);

  // Eingabetaste in Formularen mit data-ohne-enter: nichts abschicken, nirgendwohin springen
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
    if (!e.target.form || !e.target.form.hasAttribute("data-ohne-enter")) return;
    e.preventDefault();
  }, true);
})();

// Seiten für unterwegs (Lieferschein, Tour): Die Seite bleibt stehen, solange man in ein Feld tippt
// oder unterschreibt. Manche Handys und Tablets schieben die Seite beim Tippen von selbst woandershin
// (z. B. ganz nach unten zur Unterschrift). Zurückholen hilft nicht – man sähe die Seite hin- und
// herspringen. Deshalb wird sie festgestellt: Solange ein Feld den Fokus hat, liegt der Seiteninhalt
// fest an seiner Stelle (position: fixed) – es gibt dann nichts, wohin das Gerät rollen könnte.
// Verdeckt die Tastatur das Feld, verschiebt das Gerät nur seinen sichtbaren Ausschnitt.
// Wer selbst schiebt (Finger, Mausrad, Bildtasten), löst die Seite für diese Bewegung; danach steht
// sie an der neuen Stelle wieder fest. Nur auf Geräten mit Berührung (Handy, Tablet) – am PC mit Maus
// und Tastatur springt nichts, dort bleibt alles wie gewohnt.
// Formulare mit data-ohne-enter: die Eingabetaste schickt nichts ab und springt nirgendwohin
// (Zeilenumbruch im Anmerkungsfeld bleibt).
(function () {
  "use strict";
  var NACH_SCHIEBEN = 180; // ms ohne Rollen nach dem Loslassen: wieder feststellen
  var NACH_RAD = 450;      // ms nach Mausrad oder Bildtaste
  var NACH_FOKUS = 450;    // ms nach dem Verlassen eines Felds ohne neues Feld: lösen
  var fest = false;        // Seite ist festgestellt
  var stelle = 0;          // Rollstand, an dem sie festgestellt wurde
  var finger = false;      // Finger liegt auf der Seite
  var zeichnet = false;    // Finger/Stift auf dem Unterschriftsfeld
  var nachZeichnen = 0;
  var wartet = 0;
  var beruehrung = (navigator.maxTouchPoints || 0) > 0;

  function eingabe(el) {
    return !!el && (el.tagName === "TEXTAREA" || el.tagName === "SELECT" || (el.tagName === "INPUT" &&
      !/^(checkbox|radio|button|submit|hidden|range|color|file|reset|image)$/.test(el.type)));
  }
  function aktiv() {
    return zeichnet || Date.now() < nachZeichnen || eingabe(document.activeElement);
  }
  function aufFlaeche(e) {
    return !!(e.target && e.target.closest && e.target.closest("canvas[data-unterschrift]"));
  }

  function feststellen() {
    if (fest || !beruehrung || !document.body) return;
    var wurzel = document.documentElement;
    stelle = window.scrollY;
    // der Platz des Rollbalkens bleibt, sonst würde die Seite breiter
    if (window.innerWidth > wurzel.clientWidth) wurzel.style.overflowY = "scroll";
    var s = document.body.style;
    s.position = "fixed";
    s.top = (-stelle) + "px";
    s.left = "0";
    s.right = "0";
    fest = true;
    wurzel.setAttribute("data-steht-fest", "");
  }
  function loesen() {
    window.clearTimeout(wartet);
    if (!fest) return;
    var s = document.body.style;
    s.position = s.top = s.left = s.right = "";
    document.documentElement.style.overflowY = "";
    document.documentElement.removeAttribute("data-steht-fest");
    fest = false;
    window.scrollTo(0, stelle);
  }
  function spaeterFeststellen(ms) {
    window.clearTimeout(wartet);
    wartet = window.setTimeout(function () {
      if (!finger && aktiv()) feststellen();
    }, ms);
  }

  // Selbst schieben: für diese Bewegung lösen, danach an der neuen Stelle wieder feststellen
  window.addEventListener("touchstart", function (e) {
    if (aufFlaeche(e)) { feststellen(); return; }  // Unterschreiben ist kein Schieben
    finger = true;
    loesen();
  }, { passive: true, capture: true });
  function fingerWeg(e) {
    finger = !!(e.touches && e.touches.length);
    if (!finger) spaeterFeststellen(NACH_SCHIEBEN);
  }
  window.addEventListener("touchend", fingerWeg, { passive: true, capture: true });
  window.addEventListener("touchcancel", fingerWeg, { passive: true, capture: true });
  window.addEventListener("wheel", function (e) {
    if (fest) {
      // dieses Drehen am Rad fände nichts zum Rollen vor: selbst nachholen
      loesen();
      if (e.deltaMode === 0) window.scrollBy(0, e.deltaY);
    }
    if (aktiv()) spaeterFeststellen(NACH_RAD);
  }, { passive: true, capture: true });
  // rollt die Seite nach dem Loslassen noch aus, erst danach feststellen
  window.addEventListener("scroll", function () {
    if (!fest && !finger && aktiv()) spaeterFeststellen(NACH_SCHIEBEN);
  }, { passive: true });

  document.addEventListener("keydown", function (e) {
    if (/^(PageUp|PageDown|Home|End)$/.test(e.key) && e.target.tagName !== "TEXTAREA") {
      loesen();
      spaeterFeststellen(NACH_RAD);
      return;
    }
    // Tippen: spätestens jetzt steht die Seite fest
    if (eingabe(e.target) && !finger) feststellen();
  }, true);
  document.addEventListener("beforeinput", function (e) {
    if (eingabe(e.target) && !finger) feststellen();
  }, true);

  document.addEventListener("focusin", function (e) {
    if (eingabe(e.target) && !finger) feststellen();
  }, true);
  document.addEventListener("focusout", function () {
    // Wechsel in ein anderes Feld: focusin folgt gleich; sonst nach dem Schließen der Tastatur lösen
    window.setTimeout(function () { if (!aktiv()) loesen(); }, NACH_FOKUS);
  }, true);

  // Unterschreiben: währenddessen und kurz danach bleibt die Seite, wo sie ist – auch wenn die
  // Tastatur dabei zugeht
  document.addEventListener("pointerdown", function (e) {
    if (!aufFlaeche(e)) return;
    zeichnet = true;
    feststellen();
  }, true);
  function zeichnenEnde() {
    if (!zeichnet) return;
    zeichnet = false;
    nachZeichnen = Date.now() + 800;
    window.setTimeout(function () { if (!aktiv()) loesen(); }, 850);
  }
  document.addEventListener("pointerup", zeichnenEnde, true);
  document.addEventListener("pointercancel", zeichnenEnde, true);

  // Vor dem Absenden und Verlassen lösen: andere Skripte merken sich den Rollstand der Seite
  window.addEventListener("submit", loesen, true);
  window.addEventListener("pagehide", loesen, true);

  // Wurde schon ins Feld getippt, bevor dieses Skript geladen war (langsame Verbindung), gab es
  // für uns kein focusin: jetzt feststellen.
  if (eingabe(document.activeElement)) feststellen();

  // Eingabetaste in Formularen mit data-ohne-enter: nichts abschicken, nirgendwohin springen
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
    if (!e.target.form || !e.target.form.hasAttribute("data-ohne-enter")) return;
    e.preventDefault();
  }, true);
})();

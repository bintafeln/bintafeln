// Der Knopf oben links („← Adressbuch“, „← Spenden“ …) führt dorthin zurück, woher man gekommen
// ist – nicht immer zur selben Liste. Wer eine Person aus den Kontoumsätzen öffnet, kommt mit dem
// Knopf wieder zu den Kontoumsätzen; er heißt dann „← Zurück“. Ohne bekannte Herkunft (Seite direkt
// aufgerufen, nach dem Anlegen eines Eintrags) bleibt der Knopf, wie er in der Seite steht.
//
// Arbeitet rein im Browser (sessionStorage, gilt nur für das eigene Fenster): Beim Öffnen einer
// Seite wird gemerkt, von welcher anderen Seite man kam. Nicht gemerkt wird die Rückkehr über
// diesen Knopf, die Rückkehr von einer Unterseite und die Weiterleitung nach dem Absenden eines
// Formulars. Gilt für jeden Link mit der Klasse „zurueck-knopf“.
(function () {
  "use strict";
  var SCHLUESSEL = "bintafeln-herkunft";
  var UNTERWEGS = "bintafeln-herkunft-ohne"; // die nächste Seite merkt sich ihre Herkunft nicht
  var HALTBAR = 12 * 60 * 60 * 1000;
  var KURZ = 15 * 1000;
  var MAX = 60;
  var NIE = /\/(anmelden|abmelden|zwei-faktor|passwort)\//;

  function lesen(name) {
    try { return JSON.parse(sessionStorage.getItem(name) || "null"); } catch (fehler) { return null; }
  }
  function schreiben(name, wert) {
    try { sessionStorage.setItem(name, JSON.stringify(wert)); } catch (fehler) { /* ohne Speicher */ }
  }
  function entfernen(name) {
    try { sessionStorage.removeItem(name); } catch (fehler) { /* ohne Speicher */ }
  }
  function pfad(adresse) {
    try { return new URL(adresse, location.href).pathname; } catch (fehler) { return ""; }
  }

  var jetzt = Date.now();
  var hier = location.pathname;
  var stand = lesen(SCHLUESSEL) || {};
  var ohne = lesen(UNTERWEGS);
  entfernen(UNTERWEGS);

  function merken() {
    if (ohne && jetzt - ohne < KURZ) return;
    var von;
    try { von = new URL(document.referrer); } catch (fehler) { return; }
    if (von.origin !== location.origin || von.pathname === hier || NIE.test(von.pathname)) return;
    // Rückkehr von einer Seite, die von hier aus geöffnet wurde: Die eigene Herkunft bleibt
    var dort = stand[von.pathname];
    if (dort && pfad(dort.zu) === hier) return;
    stand[hier] = { zu: von.pathname + von.search, t: jetzt };
    var namen = Object.keys(stand);
    if (namen.length > MAX) {
      namen.sort(function (a, b) { return stand[a].t - stand[b].t; });
      namen.slice(0, namen.length - MAX).forEach(function (n) { delete stand[n]; });
    }
    schreiben(SCHLUESSEL, stand);
  }
  merken();

  function herkunft() {
    var h = stand[hier];
    return h && jetzt - h.t < HALTBAR ? h.zu : "";
  }

  function beschriften() {
    var zu = herkunft();
    if (!zu) return;
    document.querySelectorAll("a.zurueck-knopf").forEach(function (knopf) {
      if (knopf.dataset.zurueckFest !== undefined || knopf.dataset.zurueckWar) return;
      if (pfad(knopf.getAttribute("href")) === pfad(zu)) return; // führt ohnehin dorthin
      knopf.dataset.zurueckWar = knopf.textContent.trim();
      knopf.title = "Zurück zur vorigen Seite (sonst: " + knopf.dataset.zurueckWar.replace(/^←\s*/, "") + ")";
      knopf.textContent = "← Zurück";
    });
  }
  beschriften();
  document.addEventListener("htmx:afterSwap", beschriften);

  document.addEventListener("click", function (e) {
    var knopf = e.target.closest && e.target.closest("a.zurueck-knopf");
    if (!knopf || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    schreiben(UNTERWEGS, Date.now()); // auch der gewöhnliche Weg zurück ist keine neue Herkunft
    var zu = herkunft();
    if (!zu || knopf.dataset.zurueckFest !== undefined) return;
    // Führt der Knopf ohnehin dorthin, gilt sein eigener Link – samt Sprungmarke (z. B. „#halt-3“)
    if (pfad(knopf.getAttribute("href")) === pfad(zu)) return;
    e.preventDefault();
    location.assign(zu);
  });

  // Nach dem Absenden eines Formulars führt die Weiterleitung oft auf eine andere Seite (neu
  // angelegter Eintrag): Das Formular ist keine Herkunft, zu der man zurück möchte.
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (form && (form.getAttribute("method") || "").toLowerCase() === "post") schreiben(UNTERWEGS, Date.now());
  });
})();

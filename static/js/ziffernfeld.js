// Eigenes Ziffernfeld für unterwegs (Lieferschein, Kilometerstand): Auf Geräten mit Fingerbedienung
// öffnet ein Feld mit data-ziffernfeld="dezimal|ganz" nicht die Tastatur des Geräts, sondern einen
// Ziffernblock der Seite am unteren Bildschirmrand. Das Feld bekommt dabei nie den Fokus – so hat das
// Gerät keinen Anlass, die Seite zu verschieben. Das Skript selbst rollt die Seite nicht; welches
// Feld gerade gefüllt wird und was darin steht, zeigt die Kopfzeile des Ziffernblocks.
// Mit Maus und Tastatur (PC) bleibt alles, wie es ist.
(function () {
  "use strict";
  var finger = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  if (!finger) return;
  var LAENGE = 8;
  var felder = Array.prototype.slice.call(document.querySelectorAll("input[data-ziffernfeld]"));
  if (!felder.length) return;
  var feld = null; // das Feld, das gerade gefüllt wird
  var block = null, titel = null, wert = null, hinweis = null, weiter = null;

  felder.forEach(function (f) {
    f.readOnly = true; // keine Tastatur des Geräts, kein Fokus
    f.setAttribute("inputmode", "none");
    if (f.required) { f.required = false; f.setAttribute("data-ziffern-pflicht", ""); }
    f.classList.add("ziffern-eingabe");
  });

  function name(f) {
    var l = f.id ? document.querySelector('label[for="' + f.id + '"]') : null;
    return l ? l.textContent.trim() : (f.getAttribute("aria-label") || "");
  }
  function melden(f) {
    f.dispatchEvent(new Event("input", { bubbles: true }));
    f.dispatchEvent(new Event("change", { bubbles: true }));
  }
  function sichtbare() {
    return felder.filter(function (f) { return f.isConnected && f.offsetParent !== null && !f.disabled; });
  }
  function zeigen() {
    titel.textContent = name(feld);
    wert.textContent = feld.value || "0";
    wert.classList.toggle("leer", !feld.value);
    var liste = sichtbare();
    weiter.hidden = liste.indexOf(feld) === liste.length - 1;
  }
  function taste(text, klasse, tun, label) {
    var k = document.createElement("button");
    k.type = "button";
    k.className = "ziffern-taste" + (klasse ? " " + klasse : "");
    k.textContent = text;
    if (label) k.setAttribute("aria-label", label);
    k.addEventListener("click", function () { if (feld) { hinweis.hidden = true; tun(); zeigen(); } });
    return k;
  }
  function tippen(zeichen) {
    var v = feld.value;
    if (v.length >= LAENGE) return;
    if (zeichen === ",") {
      if (feld.getAttribute("data-ziffernfeld") !== "dezimal" || v.indexOf(",") !== -1) return;
      if (!v) v = "0";
    }
    feld.value = v + zeichen;
    melden(feld);
  }
  function bauen() {
    block = document.createElement("div");
    block.className = "ziffernfeld";
    block.setAttribute("role", "group");
    block.setAttribute("aria-label", "Ziffernfeld");
    block.setAttribute("data-ohne-ziehen", "");
    block.hidden = true;
    var kopf = document.createElement("div");
    kopf.className = "ziffern-kopf";
    titel = document.createElement("span");
    titel.className = "ziffern-titel";
    wert = document.createElement("strong");
    wert.className = "ziffern-wert";
    wert.setAttribute("aria-live", "polite");
    kopf.appendChild(titel);
    kopf.appendChild(wert);
    block.appendChild(kopf);
    hinweis = document.createElement("p");
    hinweis.className = "ziffern-hinweis";
    hinweis.textContent = "Bitte hier eintragen.";
    hinweis.hidden = true;
    block.appendChild(hinweis);
    var tasten = document.createElement("div");
    tasten.className = "ziffern-tasten";
    ["7", "8", "9", "4", "5", "6", "1", "2", "3"].forEach(function (z) {
      tasten.appendChild(taste(z, "", function () { tippen(z); }));
    });
    tasten.appendChild(taste(",", "ziffern-komma", function () { tippen(","); }, "Komma"));
    tasten.appendChild(taste("0", "", function () { tippen("0"); }));
    tasten.appendChild(taste("⌫", "ziffern-weg", function () {
      feld.value = feld.value.slice(0, -1);
      melden(feld);
    }, "Letzte Ziffer löschen"));
    block.appendChild(tasten);
    var fuss = document.createElement("div");
    fuss.className = "ziffern-fuss";
    weiter = taste("Nächstes Feld ↓", "ziffern-weiter", function () {
      var liste = sichtbare();
      var i = liste.indexOf(feld);
      if (i > -1 && i < liste.length - 1) waehlen(liste[i + 1]);
    });
    var fertig = document.createElement("button");
    fertig.type = "button";
    fertig.className = "ziffern-taste ziffern-fertig";
    fertig.textContent = "Fertig";
    fertig.addEventListener("click", schliessen);
    fuss.appendChild(weiter);
    fuss.appendChild(fertig);
    block.appendChild(fuss);
    Array.prototype.forEach.call(block.querySelectorAll("button"), ohneFokus);
    document.body.appendChild(block);
  }
  function waehlen(f) {
    if (feld) feld.classList.remove("ziffern-aktiv");
    feld = f;
    feld.classList.add("ziffern-aktiv");
    block.querySelector(".ziffern-komma").disabled = f.getAttribute("data-ziffernfeld") !== "dezimal";
  }
  function oeffnen(f) {
    if (!block) bauen();
    var aktiv = document.activeElement; // offene Tastatur (Anmerkung) schließen
    if (aktiv && aktiv !== document.body && aktiv.blur) aktiv.blur();
    waehlen(f);
    hinweis.hidden = true;
    zeigen();
    block.hidden = false;
  }
  function schliessen() {
    if (feld) feld.classList.remove("ziffern-aktiv");
    feld = null;
    if (block) block.hidden = true;
  }

  // Weder das Feld noch eine Taste nimmt den Fokus an (auch ein gesperrtes Feld bekäme ihn sonst)
  function ohneFokus(el) {
    el.addEventListener("mousedown", function (e) { e.preventDefault(); });
    el.addEventListener("focus", function () { el.blur(); });
  }
  felder.forEach(function (f) {
    ohneFokus(f);
    f.addEventListener("click", function () { oeffnen(f); });
  });
  // Tippen außerhalb (anderes Feld, Unterschrift, Knopf) schließt den Ziffernblock
  document.addEventListener("pointerdown", function (e) {
    if (!feld || block.contains(e.target) || felder.indexOf(e.target) !== -1) return;
    schliessen();
  }, true);
  // Pflichtfelder: „required“ gilt für gesperrte Felder nicht, deshalb hier
  document.addEventListener("submit", function (e) {
    var leer = sichtbare().filter(function (f) {
      return f.form === e.target && f.hasAttribute("data-ziffern-pflicht") && !f.value.trim();
    })[0];
    if (!leer) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    oeffnen(leer);
    hinweis.hidden = false;
  }, true);
})();

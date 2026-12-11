// Auswahlfelder mit data-suchwahl: statt der Liste des Browsers (die beim Tippen nur zum ersten
// Buchstaben springt) klappt eine Liste mit Suchfeld auf. Tippen grenzt ein – gesucht wird überall
// im Eintrag, also findet „Kfz“ auch „Fahrzeuge › Kfz-Steuern“. ↑/↓ wählt, Enter übernimmt, Esc
// schließt. Auf Geräten mit Fingerbedienung bleibt die gewohnte Auswahl des Geräts.
(function () {
  "use strict";
  var offen = null; // { feld, kasten, suche, liste, zeilen, aktiv }

  function grob() {
    return window.matchMedia && window.matchMedia("(pointer: coarse)").matches &&
      !window.matchMedia("(any-pointer: fine)").matches;
  }
  function normal(text) {
    return text.toLowerCase().replace(/ß/g, "ss").replace(/ä/g, "a").replace(/ö/g, "o")
      .replace(/ü/g, "u").replace(/ae/g, "a").replace(/oe/g, "o").replace(/ue/g, "u");
  }
  function fuellen(feld) {
    // wie auswahl_nachladen.js: Einträge, die nur einmal auf der Seite stehen
    if (!feld.dataset.optionen) return;
    var vorlage = document.getElementById(feld.dataset.optionen);
    delete feld.dataset.optionen;
    if (vorlage && vorlage.content) feld.appendChild(vorlage.content.cloneNode(true));
  }

  function schliessen(zurueck) {
    if (!offen) return;
    var feld = offen.feld;
    offen.kasten.remove();
    offen = null;
    feld.removeAttribute("aria-expanded");
    if (zurueck) feld.focus();
  }

  function markieren(i) {
    var sichtbar = offen.zeilen.filter(function (z) { return !z.hidden; });
    if (!sichtbar.length) { offen.aktiv = null; return; }
    i = Math.max(0, Math.min(i, sichtbar.length - 1));
    offen.zeilen.forEach(function (z) { z.classList.remove("aktiv"); });
    offen.aktiv = sichtbar[i];
    offen.aktiv.classList.add("aktiv");
    offen.aktiv.scrollIntoView({ block: "nearest" });
  }
  function stelle() {
    return offen.zeilen.filter(function (z) { return !z.hidden; }).indexOf(offen.aktiv);
  }

  function eingrenzen() {
    var worte = normal(offen.suche.value).split(/\s+/).filter(Boolean);
    var treffer = 0;
    offen.zeilen.forEach(function (z) {
      var passt = worte.every(function (w) { return z.dataset.such.indexOf(w) >= 0; });
      z.hidden = !passt;
      if (passt) treffer += 1;
    });
    offen.leer.hidden = treffer > 0;
    markieren(0);
  }

  function waehlen(zeile) {
    var feld = offen.feld, wert = zeile.dataset.wert;
    schliessen(true);
    if (feld.value === wert) return;
    feld.value = wert;
    feld.dispatchEvent(new Event("input", { bubbles: true }));
    feld.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function oeffnen(feld, anfang) {
    if (offen) schliessen(false);
    fuellen(feld);
    var kasten = document.createElement("div");
    kasten.className = "suchwahl";
    var suche = document.createElement("input");
    suche.type = "search";
    suche.className = "suchwahl-suche";
    suche.placeholder = "Tippen zum Suchen …";
    suche.setAttribute("aria-label", "Einträge durchsuchen");
    suche.autocomplete = "off";
    var liste = document.createElement("ul");
    liste.className = "suchwahl-liste";
    liste.setAttribute("role", "listbox");
    var zeilen = [];
    Array.prototype.forEach.call(feld.options, function (o) {
      if (o.disabled) return;
      var li = document.createElement("li");
      li.setAttribute("role", "option");
      li.textContent = o.textContent.trim();
      li.dataset.wert = o.value;
      li.dataset.such = normal(li.textContent);
      if (o.selected) li.classList.add("gewaehlt");
      liste.appendChild(li);
      zeilen.push(li);
    });
    var leer = document.createElement("p");
    leer.className = "suchwahl-leer";
    leer.textContent = "Kein Eintrag passt.";
    leer.hidden = true;
    kasten.appendChild(suche);
    kasten.appendChild(liste);
    kasten.appendChild(leer);
    document.body.appendChild(kasten);

    // Fest am Fenster: nach oben aufgeklappt bleibt die Liste so am Feld, auch wenn sie beim
    // Eingrenzen kürzer wird.
    var r = feld.getBoundingClientRect();
    var breite = Math.min(Math.max(r.width, 320), window.innerWidth - 16);
    kasten.style.width = breite + "px";
    kasten.style.left = Math.max(8, Math.min(r.left, window.innerWidth - breite - 8)) + "px";
    var unten = window.innerHeight - r.bottom, oben = r.top;
    if (unten < 260 && oben > unten) { // zu wenig Platz darunter: nach oben aufklappen
      liste.style.maxHeight = Math.max(120, Math.min(oben - 80, 420)) + "px";
      kasten.style.bottom = (window.innerHeight - r.top + 2) + "px";
    } else {
      liste.style.maxHeight = Math.max(120, Math.min(unten - 80, 420)) + "px";
      kasten.style.top = (r.bottom + 2) + "px";
    }

    offen = { feld: feld, kasten: kasten, suche: suche, liste: liste, zeilen: zeilen, leer: leer,
              aktiv: null };
    feld.setAttribute("aria-expanded", "true");
    var gewaehlt = zeilen.findIndex(function (z) { return z.classList.contains("gewaehlt"); });
    markieren(gewaehlt < 0 ? 0 : gewaehlt);
    suche.value = anfang || "";
    if (anfang) eingrenzen();
    suche.focus();

    suche.addEventListener("input", eingrenzen);
    suche.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); markieren(stelle() + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); markieren(stelle() - 1); }
      else if (e.key === "Enter") { e.preventDefault(); if (offen.aktiv) waehlen(offen.aktiv); }
      else if (e.key === "Escape") { e.preventDefault(); schliessen(true); }
      else if (e.key === "Tab") { schliessen(true); }
    });
    liste.addEventListener("mousedown", function (e) { e.preventDefault(); }); // Suchfeld behält den Fokus
    liste.addEventListener("click", function (e) {
      var li = e.target.closest("li");
      if (li) waehlen(li);
    });
  }

  function feldVon(e) {
    var f = e.target;
    return f && f.tagName === "SELECT" && f.hasAttribute("data-suchwahl") && !f.disabled &&
      !f.multiple && !grob() ? f : null;
  }

  document.addEventListener("mousedown", function (e) {
    var feld = feldVon(e);
    if (feld && e.button === 0) {
      e.preventDefault(); // die Liste des Browsers bleibt zu
      if (offen && offen.feld === feld) schliessen(true); else oeffnen(feld, "");
    } else if (offen && !offen.kasten.contains(e.target)) {
      schliessen(false);
    }
  }, true);

  document.addEventListener("keydown", function (e) {
    var feld = feldVon(e);
    if (!feld || e.ctrlKey || e.metaKey || e.altKey) return;
    var auf = e.key === "Enter" || e.key === " " || e.key === "ArrowDown" || e.key === "ArrowUp";
    var zeichen = e.key.length === 1 && e.key !== " ";
    if (!auf && !zeichen) return;
    e.preventDefault();
    oeffnen(feld, zeichen ? e.key : "");
  }, true);

  window.addEventListener("resize", function () { schliessen(false); });
  document.addEventListener("scroll", function (e) { // die Seite rollt weg: zu (nicht die Liste selbst)
    if (offen && !offen.kasten.contains(e.target)) schliessen(false);
  }, true);
})();

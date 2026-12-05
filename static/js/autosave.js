// Einstellungen ohne Speichern-Knopf: Formulare mit data-autosave speichern jede Änderung sofort
// (Häkchen, Auswahl und Dateien gleich, Text- und Zahlfelder kurz nach dem Tippen). Das
// Formular geht wie bisher an den Server; die Ansicht bleibt unverändert. Leitet der Server weiter,
// war das Speichern erfolgreich; sonst zeigt die Antwort die Fehler, die hier am Feld erscheinen –
// gespeichert bleibt dann der alte Wert. Ohne JavaScript bleibt der Speichern-Knopf sichtbar.
// Seit ADR 0145 auch auf Seiten, die einen vorhandenen Datensatz bearbeiten (Haushalt, Person …).
(function () {
  "use strict";

  function hinweis(feld, text, fehler) {
    var rahmen = feld.closest(".feld") || feld.parentNode;
    var alt = rahmen.querySelector(".autosave-meldung");
    if (alt) alt.remove();
    rahmen.querySelectorAll(".fehler").forEach(function (f) { f.remove(); });
    rahmen.classList.toggle("hat-fehler", !!fehler);
    var meldung = document.createElement("small");
    meldung.className = "autosave-meldung" + (fehler ? " fehler" : " autosave-ok");
    meldung.setAttribute("role", fehler ? "alert" : "status");
    meldung.textContent = text;
    rahmen.appendChild(meldung);
    if (!fehler) {
      setTimeout(function () { meldung.classList.add("autosave-weg"); }, 1500);
      setTimeout(function () { meldung.remove(); }, 2500);
    }
  }

  function fehlerAusAntwort(html, feld) {
    var dok = new DOMParser().parseFromString(html, "text/html");
    var texte = [];
    var gleich = feld.id ? dok.getElementById(feld.id) : null;
    var rahmen = gleich && (gleich.closest(".feld") || gleich.parentNode);
    if (rahmen) {
      rahmen.querySelectorAll(".fehler, .errorlist li").forEach(function (f) {
        texte.push(f.textContent.trim());
      });
    }
    if (!texte.length) {
      // Fehler an einem anderen Feld oder für das ganze Formular
      dok.querySelectorAll("form .fehler, form .errorlist li").forEach(function (f) {
        var t = f.textContent.trim();
        if (t && texte.indexOf(t) < 0) texte.push(t);
      });
    }
    return texte;
  }

  document.querySelectorAll("form[data-autosave]").forEach(function (formular) {
    var knopf = formular.querySelector("[data-autosave-knopf]") ||
      formular.querySelector('button[type="submit"]');
    // data-autosave-neu="…": Die Seite legt einen neuen Datensatz an. Er entsteht mit dem ersten
    // gültigen Speichern; die Seite bleibt stehen und bearbeitet ihn danach weiter. Bis dahin
    // sind fehlende Angaben kein Fehler, sondern der Grund, warum noch nichts gespeichert ist.
    var neu = formular.hasAttribute("data-autosave-neu");
    var sofort = null;
    if (knopf) {
      knopf.hidden = true;
      sofort = document.createElement("p");
      sofort.className = "hinweis autosave-hinweis";
      sofort.textContent = (neu && formular.getAttribute("data-autosave-neu")) ||
        "Änderungen werden sofort gespeichert.";
      knopf.parentNode.insertBefore(sofort, knopf);
    }

    // Der Datensatz ist angelegt: ab jetzt an seine Adresse speichern, ohne die Seite neu zu
    // laden (wer tippt, tippt weiter). Versteckte Felder der Bearbeiten-Seite kommen dazu.
    function angelegt(adresse, dok) {
      neu = false;
      formular.removeAttribute("data-autosave-neu");
      formular.setAttribute("action", adresse);
      window.history.replaceState(null, "", adresse);
      if (sofort) sofort.textContent = "Angelegt. Änderungen werden sofort gespeichert.";
      var ziel = dok.querySelector("form[data-autosave]");
      if (!ziel) return;
      ziel.querySelectorAll('input[type="hidden"][name]').forEach(function (h) {
        if (h.name === "csrfmiddlewaretoken" || /-(TOTAL_FORMS|INITIAL_FORMS|id)$/.test(h.name)) return;
        if (formular.querySelector('input[type="hidden"][name="' + h.name + '"]')) return;
        formular.appendChild(document.importNode(h, true));
      });
    }
    var kette = Promise.resolve();

    // Grobe Größe der Anfrage: je Feld Name, Wert (Umlaute zählen mehrfach) und die Trennzeilen
    function klein(daten) {
      var summe = 0;
      daten.forEach(function (wert, name) {
        summe += name.length + (typeof wert === "string" ? wert.length * 3 : 0) + 150;
      });
      return summe < 40000;
    }

    function speichern(feld, auftrag) {
      var daten = new FormData(formular);
      if (knopf && knopf.name) daten.append(knopf.name, knopf.value);
      var mitDatei = Array.prototype.some.call(formular.querySelectorAll('input[type="file"]'),
        function (d) { return d.files && d.files.length; });
      return fetch(formular.action || window.location.href, {
        method: "POST", body: daten, credentials: "same-origin",
        // auch wenn man gleich weiterklickt – aber nur bei kleinen Formularen: Der Browser lässt
        // solche Anfragen nur bis 64 KB zu und lehnt größere ab („keine Verbindung“)
        keepalive: !mitDatei && klein(daten),
        headers: { "X-Requested-With": "XMLHttpRequest" },
      }).then(function (antwort) {
        return antwort.text().then(function (html) {
          var fehler = antwort.redirected ? [] : fehlerAusAntwort(html, feld);
          if (!antwort.ok) fehler = fehler.length ? fehler : ["Nicht gespeichert (Fehler " + antwort.status + ")."];
          if (fehler.length && neu) {
            // noch nicht angelegt: sagen, was fehlt, ohne das Feld rot zu machen
            hinweis(feld, "Noch nicht gespeichert: " + fehler.join(" "), false);
          } else if (fehler.length) {
            hinweis(feld, fehler.join(" "), true);
          } else {
            hinweis(feld, "✓ gespeichert", false);
            if (neu && antwort.redirected &&
                new URL(antwort.url).pathname !== window.location.pathname) {
              angelegt(antwort.url, new DOMParser().parseFromString(html, "text/html"));
            }
            // Hat sich mit dem Speichern die Adresse der Seite geändert (z. B. neue
            // Kundennummer), dorthin wechseln – sonst gingen alle Links ins Leere
            if (formular.hasAttribute("data-autosave-folgen") && antwort.redirected &&
                new URL(antwort.url).pathname !== window.location.pathname) {
              window.location.replace(antwort.url);
              return;
            }
            // Teile der Seite, die von den Einstellungen abhängen, aus der neuen Seite übernehmen
            var frisch = new DOMParser().parseFromString(html, "text/html");
            document.querySelectorAll("[data-autosave-aktualisieren][id]").forEach(function (alt) {
              var ersatz = frisch.getElementById(alt.id);
              if (ersatz) alt.innerHTML = ersatz.innerHTML;
            });
            if (feld.type === "file") feld.value = "";  // nicht beim nächsten Mal erneut hochladen
            return zeilenAbgleichen(feld, auftrag);
          }
        });
      }).catch(function () {
        hinweis(feld, "Nicht gespeichert – keine Verbindung. Bitte erneut versuchen.", true);
      });
    }

    // Zeilentabellen (Django-Formsets, [data-autosave-zeilen] am <tbody>): Nach dem Speichern hat
    // eine neue Zeile eine Kennung, und es gibt wieder freie Zeilen. Ohne Abgleich legte das
    // nächste Speichern die Zeile noch einmal an. Deshalb die Seite frisch holen: Kennungen und
    // Zähler immer übernehmen, fehlende Zeilen anhängen; die ganze Tabelle nur ersetzen, wenn
    // niemand darin tippt oder eine Zeile entfernt wurde (dann verschieben sich die Nummern).
    function zeilenAbgleichen(feld, auftrag) {
      var tabellen = formular.querySelectorAll("[data-autosave-zeilen][id]");
      if (!tabellen.length) return null;
      return fetch(window.location.href, { credentials: "same-origin" }).then(function (antwort) {
        return antwort.ok ? antwort.text() : null;
      }).then(function (html) {
        if (!html) return;
        var neu = new DOMParser().parseFromString(html, "text/html");
        var entfernt = feld.type === "checkbox" && /-DELETE$/.test(feld.name || "");
        // Wartet schon das nächste Speichern (z. B. gleich noch einmal verschoben), die Zeilen
        // nicht überschreiben – sonst ginge diese neue Änderung verloren
        var spaeter = auftrag !== auftraege;
        neu.querySelectorAll('input[type="hidden"][name]').forEach(function (h) {
          if (!/-(TOTAL_FORMS|INITIAL_FORMS|id)$/.test(h.name)) return;
          var alt = formular.querySelector('input[type="hidden"][name="' + h.name + '"]');
          // Kennungen nur für neu angelegte Zeilen: Wurde inzwischen verschoben, passen die
          // Nummern der Zeilen nicht mehr zu denen der Seite vom Server
          if (alt && (!/-id$/.test(h.name) || !alt.value)) alt.value = h.value;
        });
        tabellen.forEach(function (alt) {
          var ersatz = neu.getElementById(alt.id);
          if (!ersatz) return;
          if (spaeter) {
            // nur fehlende Zeilen anhängen
          } else if (entfernt || !alt.contains(document.activeElement) ||
              !tippfeld(document.activeElement)) {
            // auch nach ↑/↓ (Fokus auf dem Knopf): Zeilen stehen dann in neuer Reihenfolge
            alt.innerHTML = ersatz.innerHTML;
            return;
          }
          // Zeilen, in denen gerade niemand tippt, zeigen den gespeicherten Stand
          for (var z = 0; !spaeter && z < alt.children.length && z < ersatz.children.length; z++) {
            if (!alt.children[z].contains(document.activeElement)) {
              alt.children[z].innerHTML = ersatz.children[z].innerHTML;
            }
          }
          for (var i = alt.children.length; i < ersatz.children.length; i++) {
            alt.appendChild(document.importNode(ersatz.children[i], true));
          }
        });
        // z. B. reihenfolge.js setzt Griff und Pfeile in die neuen Zeilen
        tabellen.forEach(function (alt) {
          alt.dispatchEvent(new CustomEvent("autosave:zeilen", { bubbles: true }));
        });
      }).catch(function () { /* beim nächsten Speichern wieder */ });
    }

    var zeit = null, offen = null, auftraege = 0;
    function einreihen(feld) {
      clearTimeout(zeit);
      offen = null;
      var auftrag = ++auftraege;
      kette = kette.then(function () { return speichern(feld, auftrag); });
    }
    function tippfeld(feld) {
      return feld.tagName === "TEXTAREA" ||
        ["text", "number", "email", "url", "tel", "password", "search"].indexOf(feld.type) >= 0;
    }
    formular.addEventListener("input", function (ereignis) {
      var feld = ereignis.target;
      if (!feld.name || !tippfeld(feld) || feld.closest("[data-nicht-autosave]")) return;
      clearTimeout(zeit);
      offen = feld;
      // data-autosave-spaet: erst beim Verlassen des Feldes (halb getippt wäre hier falsch)
      if (feld.hasAttribute("data-autosave-spaet")) return;
      zeit = setTimeout(function () { einreihen(feld); }, 1200);
    });
    formular.addEventListener("change", function (ereignis) {
      var feld = ereignis.target;
      if (!feld.name || feld.closest("[data-nicht-autosave]")) return;
      if (tippfeld(feld) && offen !== feld) return;  // schon gespeichert, nichts mehr offen
      einreihen(feld);
    });
    // Enter in einem Textfeld speichert ebenfalls, ohne die Seite zu verlassen
    formular.addEventListener("submit", function (ereignis) {
      // Andere Knöpfe im selben Formular (Vorschau, PDF in neuem Fenster) tun weiter ihre Sache
      var ausloeser = ereignis.submitter;
      if (ausloeser && ausloeser !== knopf && ausloeser.tagName === "BUTTON" &&
          (ausloeser.name || ausloeser.hasAttribute("formaction"))) return;
      ereignis.preventDefault();
      var feld = document.activeElement && formular.contains(document.activeElement)
        ? document.activeElement : formular.querySelector("[name]");
      einreihen(feld);
    });
    // Noch nicht gespeicherte Eingabe beim Verlassen der Seite mitnehmen
    window.addEventListener("pagehide", function () { if (offen) einreihen(offen); });
  });
})();

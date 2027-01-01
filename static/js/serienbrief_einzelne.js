// Serienbrief: einzelne Empfänger aus dem Adressbuch suchen und dazunehmen.
// Die Treffer liefert serienbriefe:empfaenger_suchen; gewählt wird über versteckte Felder „einzelne“.
(function () {
  "use strict";
  const kasten = document.getElementById("sb-einzelne");
  if (!kasten) return;
  const feld = document.getElementById("sb-einzeln-suche");
  const treffer = document.getElementById("sb-einzeln-treffer");
  const gewaehlt = document.getElementById("sb-einzeln-gewaehlt");
  let zeit = null;
  let nummer = 0;

  function schonDa(pk) {
    return !!gewaehlt.querySelector('input[name="einzelne"][value="' + pk + '"]');
  }

  function suchen() {
    const text = feld.value.trim();
    if (text.length < 2) {
      treffer.replaceChildren();
      return;
    }
    const meine = ++nummer;
    fetch(kasten.dataset.adresse + "?q=" + encodeURIComponent(text), {
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    })
      .then(function (a) { return a.ok ? a.text() : ""; })
      .then(function (html) {
        if (meine !== nummer) return; // eine spätere Suche ist schneller gewesen
        treffer.innerHTML = html;
        treffer.querySelectorAll("[data-sb-dazu]").forEach(function (k) {
          if (schonDa(k.dataset.sbDazu)) k.disabled = true;
        });
      });
  }

  feld.addEventListener("input", function () {
    clearTimeout(zeit);
    zeit = setTimeout(suchen, 250);
  });
  feld.addEventListener("keydown", function (e) {
    if (e.key === "Enter") e.preventDefault(); // nicht das ganze Formular absenden
  });

  // Schon getippt, bevor dieses Skript geladen war (langsame Leitung): gleich suchen
  if (feld.value.trim()) suchen();

  treffer.addEventListener("click", function (e) {
    const k = e.target.closest("[data-sb-dazu]");
    if (!k || schonDa(k.dataset.sbDazu)) return;
    const li = document.createElement("li");
    const versteckt = document.createElement("input");
    versteckt.type = "hidden";
    versteckt.name = "einzelne";
    versteckt.value = k.dataset.sbDazu;
    li.append(versteckt, document.createTextNode(k.dataset.sbName));
    if (k.dataset.sbOrt) {
      const ort = document.createElement("small");
      ort.className = "leise";
      ort.textContent = " · " + k.dataset.sbOrt;
      li.append(" ", ort);
    }
    const weg = document.createElement("button");
    weg.type = "button";
    weg.className = "knopf-klein knopf-zweitrangig";
    weg.dataset.sbWeg = "";
    weg.setAttribute("aria-label", k.dataset.sbName + " herausnehmen");
    weg.textContent = "×";
    li.append(" ", weg);
    gewaehlt.append(li);
    k.disabled = true;
    feld.focus();
  });

  gewaehlt.addEventListener("click", function (e) {
    const k = e.target.closest("[data-sb-weg]");
    if (!k) return;
    const li = k.closest("li");
    const pk = li.querySelector('input[name="einzelne"]').value;
    li.remove();
    const t = treffer.querySelector('[data-sb-dazu="' + pk + '"]');
    if (t) t.disabled = false;
  });
})();

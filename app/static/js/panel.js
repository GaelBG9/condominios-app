/*
 * Small helpers of the staff panel (task 1B.2). Everything works without
 * this file; it only makes the panel quicker to use with the mouse.
 *
 * 1. Clickable rows: a row with class "fila-enlace" opens the link of its
 *    first cell (a real <a>, so the keyboard and screen readers use it).
 * 2. User menu: closes when clicking elsewhere or pressing Escape.
 * 3. Copy buttons: a button with data-copiar="id" copies that field.
 * 4. Check all / none: a button with data-marcar="todas" or "ninguna"
 *    checks or unchecks every checkbox of its <fieldset> (task 1B.6).
 *    Elements with data-solo-js stay hidden until this file runs.
 * 5. Common amount: typing in a field with data-monto-comun copies the
 *    value into the data-monto-unidad fields of its form that are empty
 *    or still hold the previous common amount (task 1B.7). An amount typed
 *    by hand for one unit is kept.
 */
(function () {
  "use strict";

  // 1. Clickable rows ------------------------------------------------------
  document.addEventListener("click", function (evento) {
    var fila = evento.target.closest("tr.fila-enlace");
    if (!fila) {
      return;
    }
    // A click on the link itself, or on another control, does its own work.
    if (evento.target.closest("a, button, input, select, textarea, label")) {
      return;
    }
    // Do not open the row when the person was selecting text.
    if (String(window.getSelection())) {
      return;
    }
    var enlace = fila.querySelector("a.enlace-fila");
    if (!enlace) {
      return;
    }
    // Ctrl/Cmd + click opens a new tab, as with a normal link.
    if (evento.ctrlKey || evento.metaKey) {
      window.open(enlace.href, "_blank", "noopener");
    } else {
      window.location.href = enlace.href;
    }
  });

  // 2. User menu -----------------------------------------------------------
  document.addEventListener("click", function (evento) {
    document.querySelectorAll("details.menu-usuario[open]").forEach(function (menu) {
      if (!menu.contains(evento.target)) {
        menu.removeAttribute("open");
      }
    });
  });

  document.addEventListener("keydown", function (evento) {
    if (evento.key !== "Escape") {
      return;
    }
    document.querySelectorAll("details.menu-usuario[open]").forEach(function (menu) {
      menu.removeAttribute("open");
      menu.querySelector("summary").focus();
    });
  });

  // 3. Copy buttons --------------------------------------------------------
  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("button[data-copiar]");
    if (!boton) {
      return;
    }
    var campo = document.getElementById(boton.dataset.copiar);
    if (!campo) {
      return;
    }
    campo.select();
    var avisar = function () {
      // Keep the first text, so a double click never leaves "Copiado".
      var texto = boton.dataset.texto || (boton.dataset.texto = boton.textContent);
      boton.textContent = "Copiado";
      setTimeout(function () {
        boton.textContent = texto;
      }, 1500);
    };
    if (navigator.clipboard) {
      navigator.clipboard.writeText(campo.value).then(avisar);
    } else {
      document.execCommand("copy");
      avisar();
    }
  });

  // 4. Check all / none ----------------------------------------------------
  document.querySelectorAll("[data-solo-js]").forEach(function (elemento) {
    elemento.hidden = false;
  });

  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("button[data-marcar]");
    if (!boton) {
      return;
    }
    var grupo = boton.closest("fieldset");
    if (!grupo) {
      return;
    }
    var marcar = boton.dataset.marcar === "todas";
    grupo.querySelectorAll('input[type="checkbox"]').forEach(function (casilla) {
      casilla.checked = marcar;
    });
  });

  // 5. Common amount -------------------------------------------------------
  document.querySelectorAll("[data-monto-comun]").forEach(function (comun) {
    comun.dataset.anterior = comun.value;
  });

  document.addEventListener("input", function (evento) {
    var comun = evento.target;
    if (!comun.matches("[data-monto-comun]")) {
      return;
    }
    var anterior = comun.dataset.anterior || "";
    comun.form.querySelectorAll("[data-monto-unidad]").forEach(function (monto) {
      if (monto.value === "" || monto.value === anterior) {
        monto.value = comun.value;
      }
    });
    comun.dataset.anterior = comun.value;
  });
})();

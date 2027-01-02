// Live total of the correction form (task 2.8). Only a preview: the server
// adds the amounts again and writes the total in words when saving. Without
// JavaScript the form works the same, without the preview.
(function () {
  "use strict";

  var form = document.getElementById("form-corregir");
  if (!form) {
    return;
  }
  var bloque = form.querySelector("[data-total]");
  var letra = form.querySelector("[data-total-letra]");
  var espera = null;
  var ultimo = null;

  function recalcular() {
    var centavos = 0; // whole numbers, to avoid 0.1 + 0.2 = 0.30000000000000004
    var valido = true;
    form.querySelectorAll("[data-sumando]").forEach(function (campo) {
      var numero = Number(campo.value);
      if (campo.value.trim() === "" || !Number.isFinite(numero) || numero < 0) {
        valido = false;
      }
      centavos += Math.round(numero * 100);
    });
    bloque.hidden = !valido;
    clearTimeout(espera);
    if (!valido) {
      ultimo = null;
      return;
    }
    var total = (centavos / 100).toFixed(2);
    if (total === ultimo) {
      return;
    }
    ultimo = total;
    form.querySelector("[data-total-numero]").textContent = total;
    letra.textContent = "";
    espera = setTimeout(function () {
      fetch(form.dataset.urlLetra + "?total=" + encodeURIComponent(total))
        .then(function (respuesta) {
          return respuesta.ok ? respuesta.json() : {};
        })
        .then(function (datos) {
          if (ultimo === total) {
            letra.textContent = datos.letra || "";
          }
        })
        .catch(function () {});
    }, 300);
  }

  form.addEventListener("input", recalcular);
  recalcular();
})();

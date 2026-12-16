// Live preview of the amounts on the validation form (task 1.8).
//
// It repeats the arithmetic of app/cobranza/montos.py only to show the
// result while the staff types. The server computes again with the
// "Calcular" button (and, from task 1.11, when validating): those are the
// amounts that count. Without JavaScript the page still works.
//
// Amounts are handled in centavos (whole numbers) to avoid the rounding
// errors of decimal numbers in JavaScript (0.1 + 0.2 = 0.30000000000000004).
(function () {
  "use strict";

  var form = document.getElementById("form-validar");
  if (!form) {
    return;
  }

  // "4754.00" -> 475400; empty or invalid -> null.
  function aCentavos(texto) {
    if (texto === null || texto.trim() === "") {
      return null;
    }
    var numero = Number(texto);
    if (!Number.isFinite(numero) || numero < 0) {
      return null;
    }
    return Math.round(numero * 100);
  }

  function aTexto(centavos) {
    return (centavos / 100).toFixed(2);
  }

  function campo(nombre) {
    return form.querySelector('[data-monto="' + nombre + '"]');
  }

  function mostrar(nombre, centavos) {
    var elemento = form.querySelector('[data-desglose="' + nombre + '"]');
    if (elemento) {
      elemento.textContent = aTexto(centavos);
    }
  }

  // Same rule as moratorio_propuesto(): on the maintenance fee only (R13).
  function moratorioPropuesto(mantenimiento) {
    var tipo = form.dataset.moratorioTipo;
    var valor = aCentavos(form.dataset.moratorioValor) || 0;
    if (tipo === "porcentaje") {
      // valor is a percentage in hundredths: 20 % -> 2000.
      return Math.round((mantenimiento * valor) / 10000);
    }
    if (tipo === "monto_fijo") {
      return valor;
    }
    return 0;
  }

  function recalcular() {
    var mantenimiento = aCentavos(campo("mantenimiento").value);
    var valido = mantenimiento !== null;
    form.querySelector('[data-desglose="montos"]').hidden = !valido;
    form.querySelector('[data-desglose="aviso"]').hidden = valido;
    if (!valido) {
      return;
    }

    var sumada = 0;
    form.querySelectorAll("[data-extraordinaria]").forEach(function (casilla) {
      var monto = aCentavos(casilla.dataset.montoParcialidad) || 0;
      if (casilla.dataset.extraordinaria === "sumada_al_mensual") {
        if (casilla.checked) {
          sumada += monto;
        }
      } else {
        var separado = form.querySelector(
          '[data-recibo-separado="' + casilla.name.split("_").pop() + '"]'
        );
        if (separado) {
          separado.hidden = !casilla.checked;
        }
      }
    });

    var propuesto = moratorioPropuesto(mantenimiento);
    var moratorio = 0;
    var pagoTardio = campo("pago_tardio");
    if (pagoTardio && pagoTardio.checked) {
      var escrito = aCentavos(campo("moratorio").value);
      moratorio = escrito === null ? propuesto : escrito;
    }

    mostrar("mantenimiento", mantenimiento);
    mostrar("extraordinaria_sumada", sumada);
    mostrar("moratorio", moratorio);
    mostrar("moratorio_propuesto", propuesto);
    var total = mantenimiento + sumada + moratorio;
    mostrar("total", total);

    // The total in words (R7) is written only by the server
    // (app/cobranza/letra.py): if the total changed since the page was
    // computed, hide the old text and ask for "Calcular".
    var letra = form.querySelector('[data-desglose="total_letra"]');
    var vigente = aCentavos(letra.dataset.total) === total;
    letra.hidden = !vigente;
    form.querySelector('[data-desglose="total_letra_pendiente"]').hidden = vigente;
  }

  form.addEventListener("input", recalcular);
  form.addEventListener("change", recalcular);
  recalcular();
})();

// Live preview of the amounts on the validation form (task 1.8).
//
// It repeats the arithmetic of app/cobranza/montos.py only to show the
// result while the staff types. The server computes again when validating
// (task 1.11): those are the amounts that count. The total in words is
// asked to the server (validacion:total_en_letra), so its wording lives in
// app/cobranza/letra.py only. With this script the "Calcular" button is
// not needed and is hidden; without JavaScript the page still works with it.
//
// It also keeps the proposed maintenance in step with the months (R24):
// changing "número de meses" or "anual" proposes the fee times the months,
// but only while the field still holds the previous proposal (the same
// rule as the common amount of task 1B.7 in panel.js). An amount typed by
// hand is never changed.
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

  // The surcharge chosen in "¿Cuándo pagó?" (R25), or null if on time.
  function recargoElegido() {
    return form.querySelector('[name="puntualidad"][data-recargo-tipo]:checked');
  }

  // Same rule as moratorio_propuesto(): a percentage is computed on the
  // maintenance fee only (R13).
  function moratorioPropuesto(mantenimiento, recargo) {
    if (!recargo) {
      return 0;
    }
    var valor = aCentavos(recargo.dataset.recargoValor) || 0;
    if (recargo.dataset.recargoTipo === "porcentaje") {
      // valor is a percentage in hundredths: 20 % -> 2000.
      return Math.round((mantenimiento * valor) / 10000);
    }
    return valor;
  }

  // Months of the form: "anual" is twelve; an invalid number is null.
  function mesesElegidos() {
    var anual = form.querySelector('[name="anual"]');
    if (anual && anual.checked) {
      return 12;
    }
    var numero = form.querySelector('[name="num_meses"]');
    if (!numero) {
      return 1;
    }
    var meses = Number(numero.value);
    return Number.isInteger(meses) && meses >= 1 && meses <= 12 ? meses : null;
  }

  function seguirMeses(evento) {
    var nombre = evento.target.name;
    if (nombre !== "num_meses" && nombre !== "anual") {
      return;
    }
    var mantenimiento = campo("mantenimiento");
    var propuesto = campo("mantenimiento_propuesto");
    var cuota = aCentavos(mantenimiento.dataset.cuota || "");
    var meses = mesesElegidos();
    if (!propuesto || cuota === null || meses === null) {
      return;
    }
    var escrito = mantenimiento.value;
    if (escrito !== "" && aCentavos(escrito) !== aCentavos(propuesto.value)) {
      return; // typed by hand: kept as it is
    }
    var nuevo = aTexto(cuota * meses);
    mantenimiento.value = nuevo;
    propuesto.value = nuevo;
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

    var recargo = recargoElegido();
    var propuesto = moratorioPropuesto(mantenimiento, recargo);
    var moratorio = 0;
    if (recargo) {
      var escrito = aCentavos(campo("moratorio").value);
      moratorio = escrito === null ? propuesto : escrito;
    }

    mostrar("mantenimiento", mantenimiento);
    mostrar("extraordinaria_sumada", sumada);
    mostrar("moratorio", moratorio);
    mostrar("moratorio_propuesto", propuesto);
    var total = mantenimiento + sumada + moratorio;
    mostrar("total", total);

    actualizarLetra(total);
  }

  // The total in words (R7) is written only by the server. While the answer
  // comes the old text is shown dimmed; the request waits until the typing
  // pauses, and only the answer for the latest total is used.
  var espera = null;
  var pedido = null;

  function actualizarLetra(total) {
    var letra = form.querySelector('[data-desglose="total_letra"]');
    var pendiente = form.querySelector('[data-desglose="total_letra_pendiente"]');
    var texto = aTexto(total);
    clearTimeout(espera);
    if (aCentavos(letra.dataset.total) === total) {
      pedido = null;
      letra.classList.remove("actualizando");
      letra.hidden = false;
      pendiente.hidden = true;
      return;
    }
    letra.classList.add("actualizando");
    espera = setTimeout(function () {
      pedido = texto;
      fetch(form.dataset.urlLetra + "?total=" + encodeURIComponent(texto), {
        headers: { Accept: "application/json" },
      })
        .then(function (respuesta) {
          if (!respuesta.ok) {
            throw new Error(respuesta.status);
          }
          return respuesta.json();
        })
        .then(function (datos) {
          if (pedido !== texto) {
            return; // an older answer: a newer total was asked meanwhile
          }
          letra.textContent = datos.letra;
          letra.dataset.total = texto;
          letra.classList.remove("actualizando");
          letra.hidden = false;
          pendiente.hidden = true;
        })
        .catch(function () {
          if (pedido !== texto) {
            return;
          }
          // No answer (offline, session ended): ask for the button again.
          letra.hidden = true;
          pendiente.hidden = false;
          calcular.hidden = false;
        });
    }, 300);
  }

  var calcular = form.querySelector("[data-calcular]");
  calcular.hidden = true;

  // Before recalcular, so the preview already uses the new amount.
  form.addEventListener("input", seguirMeses);
  form.addEventListener("change", seguirMeses);
  form.addEventListener("input", recalcular);
  form.addEventListener("change", recalcular);
  recalcular();
})();

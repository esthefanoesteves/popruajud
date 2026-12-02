/* Painel em tempo real (RF-15): atualiza os números sem recarregar a página e mostra a dica do gráfico.
   Na atualização, os números antigos continuam na tela (mais claros) até chegarem os novos. */
(function () {
  "use strict";

  function ligarDicas(raiz) {
    raiz.querySelectorAll(".grafico").forEach(function (grafico) {
      var dica = grafico.querySelector(".dica");
      if (!dica) return;
      function mostrar(coluna) {
        var partes = (coluna.dataset.descricao || "").split(". ");
        dica.textContent = "";
        var titulo = document.createElement("strong");
        titulo.textContent = partes[0] || "";
        dica.appendChild(titulo);
        dica.appendChild(document.createTextNode(partes.slice(1).join(". ")));
        var caixa = grafico.getBoundingClientRect();
        var alvo = coluna.getBoundingClientRect();
        dica.style.left = (alvo.left - caixa.left + alvo.width / 2) + "px";
        dica.style.top = Math.max(alvo.top - caixa.top - 6, 0) + "px";
        dica.hidden = false;
      }
      function esconder() { dica.hidden = true; }
      grafico.querySelectorAll(".coluna").forEach(function (coluna) {
        coluna.addEventListener("pointerenter", function () { mostrar(coluna); });
        coluna.addEventListener("pointerleave", esconder);
        coluna.addEventListener("focus", function () { mostrar(coluna); });
        coluna.addEventListener("blur", esconder);
      });
    });
  }

  function ligarAtualizacao() {
    var area = document.getElementById("numeros");
    if (!area || !area.dataset.atualizar) return;
    var segundos = Math.max(parseInt(area.dataset.atualizar, 10) || 30, 10);
    setInterval(async function () {
      if (document.hidden) return;
      area.classList.add("atualizando");
      try {
        var resposta = await fetch(area.dataset.url, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } });
        if (resposta.ok) {
          area.innerHTML = await resposta.text();
          ligarDicas(area);
        }
      } catch (e) { /* sem conexão: mantém os números da tela */ }
      area.classList.remove("atualizando");
    }, segundos * 1000);
  }

  document.addEventListener("DOMContentLoaded", function () {
    ligarDicas(document);
    ligarAtualizacao();
    document.querySelectorAll("[data-enviar-ao-mudar]").forEach(function (campo) {
      campo.addEventListener("change", function () { campo.form.submit(); });
    });
    document.querySelectorAll("[data-imprimir]").forEach(function (botao) {
      botao.addEventListener("click", function () { window.print(); });
    });
  });
})();

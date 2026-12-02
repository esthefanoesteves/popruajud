/* Envio para o servidor com o token CSRF e tratamento da sessão expirada (E5). */
(function () {
  "use strict";

  function csrf() {
    var campo = document.querySelector("input[name=csrfmiddlewaretoken]");
    return campo ? campo.value : "";
  }

  function mostrar(elemento, texto, tipo) {
    if (!elemento) return;
    elemento.textContent = texto || "";
    elemento.className = texto ? "aviso aviso-" + (tipo || "info") : "";
    elemento.hidden = !texto;
  }

  /* Envia um FormData por POST e devolve {status, ok, corpo}. Corpo é o JSON da resposta ou null. */
  async function enviar(url, dados) {
    var resposta;
    try {
      resposta = await fetch(url, {
        method: "POST",
        body: dados || new FormData(),
        credentials: "same-origin",
        headers: { "X-CSRFToken": csrf(), "Accept": "application/json", "X-Requested-With": "fetch" },
      });
    } catch (erro) {
      return { status: 0, ok: false, corpo: { erro: "Sem conexão com o servidor do mutirão. Tente de novo." } };
    }
    var corpo = null;
    try { corpo = await resposta.json(); } catch (e) { corpo = null; }

    // Sessão expirada (401) ou posto que deixou de valer (409): avisa e leva para a tela certa.
    if (corpo && (corpo.entrar || corpo.redirecionar)) {
      var destino = corpo.entrar || corpo.redirecionar;
      setTimeout(function () { window.location.href = destino; }, 1800);
    }
    if (!corpo) {
      corpo = {
        erro: resposta.status === 403
          ? "A página ficou desatualizada. Recarregue a página e tente de novo."
          : "Erro no servidor (" + resposta.status + "). Tente de novo.",
      };
    }
    return { status: resposta.status, ok: resposta.ok, corpo: corpo };
  }

  window.Pop = { csrf: csrf, enviar: enviar, mostrar: mostrar };
})();

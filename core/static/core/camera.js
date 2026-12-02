/* Câmera das telas do celular: ao vivo quando o navegador permite (HTTPS ou localhost) e,
   como plano B, a câmera nativa do celular por um campo de arquivo (E3).
   A foto sai sempre como JPEG de no máximo 640 px de largura, o tamanho em que o servidor trabalha.
   Usada no credenciamento (foto de referência) e nos postos (identificação por face ou QR). */
(function () {
  "use strict";

  var LARGURA_MAXIMA = 640;

  function suportaAoVivo() {
    return !!(window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  }

  function parar(video) {
    var fluxo = video && video.srcObject;
    if (fluxo) {
      fluxo.getTracks().forEach(function (trilha) { trilha.stop(); });
      video.srcObject = null;
    }
  }

  /* modo: "environment" (câmera de trás, padrão: o operador aponta para a pessoa) ou "user" (frontal). */
  async function iniciar(video, modo) {
    parar(video);
    var fluxo = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: modo || "environment" }, width: { ideal: 1280 }, height: { ideal: 960 } },
    });
    video.setAttribute("playsinline", "");
    video.muted = true;
    video.srcObject = fluxo;
    await video.play();
    return fluxo;
  }

  function paraJpeg(fonte, largura, altura, larguraMaxima) {
    var escala = Math.min(1, (larguraMaxima || LARGURA_MAXIMA) / largura);
    var tela = document.createElement("canvas");
    tela.width = Math.round(largura * escala);
    tela.height = Math.round(altura * escala);
    tela.getContext("2d").drawImage(fonte, 0, 0, tela.width, tela.height);
    return new Promise(function (ok, falha) {
      tela.toBlob(function (blob) {
        if (blob) ok(blob); else falha(new Error("Não foi possível gerar a foto."));
      }, "image/jpeg", 0.9);
    });
  }

  function capturar(video, larguraMaxima) {
    if (!video || !video.videoWidth) return Promise.reject(new Error("A câmera ainda não abriu."));
    return paraJpeg(video, video.videoWidth, video.videoHeight, larguraMaxima);
  }

  /* Foto tirada pela câmera nativa (campo de arquivo): reduz e converte para JPEG. */
  async function reduzirArquivo(arquivo, larguraMaxima) {
    if (window.createImageBitmap) {
      try {
        var mapa = await createImageBitmap(arquivo);
        return await paraJpeg(mapa, mapa.width, mapa.height, larguraMaxima);
      } catch (e) { /* segue para o caminho com <img> */ }
    }
    var endereco = URL.createObjectURL(arquivo);
    try {
      var imagem = await new Promise(function (ok, falha) {
        var img = new Image();
        img.onload = function () { ok(img); };
        img.onerror = function () { falha(new Error("Imagem inválida.")); };
        img.src = endereco;
      });
      return await paraJpeg(imagem, imagem.naturalWidth, imagem.naturalHeight, larguraMaxima);
    } finally {
      URL.revokeObjectURL(endereco);
    }
  }

  function mensagemDeErro(erro) {
    var nome = erro && erro.name;
    if (nome === "NotAllowedError" || nome === "SecurityError") {
      return "A câmera foi bloqueada. Use o botão “Abrir câmera do celular”.";
    }
    if (nome === "NotFoundError" || nome === "OverconstrainedError") {
      return "Nenhuma câmera encontrada. Use o botão “Abrir câmera do celular”.";
    }
    return "Não foi possível abrir a câmera. Use o botão “Abrir câmera do celular”.";
  }

  window.PopCamera = {
    LARGURA_MAXIMA: LARGURA_MAXIMA,
    suportaAoVivo: suportaAoVivo,
    iniciar: iniciar,
    parar: parar,
    capturar: capturar,
    reduzirArquivo: reduzirArquivo,
    mensagemDeErro: mensagemDeErro,
  };
})();

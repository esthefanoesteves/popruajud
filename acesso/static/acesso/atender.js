/* Identificação no posto (UC-08): pelo rosto, com um toque, ou pela credencial QR, com leitura automática.
   O celular só captura a imagem; o servidor compara o rosto ou lê o QR. */
(function () {
  "use strict";

  var raiz = document.getElementById("identificacao");
  if (!raiz) return;

  var video = document.getElementById("video");
  var espera = document.getElementById("camera-espera");
  var status = document.getElementById("status-ident");
  var moldura = document.getElementById("moldura");
  var acoesFace = document.getElementById("acoes-face");
  var acoesQr = document.getElementById("acoes-qr");
  var arquivo = document.getElementById("arquivo-ident");

  var modo = raiz.dataset.modo === "qr" ? "qr" : "face";
  var modoCamera = "environment";
  var aoVivo = false;
  var ocupado = false;
  var saindo = false;
  var timerQr = null;
  var INTERVALO_QR = 700;

  function avisar(texto, tipo) {
    status.textContent = texto || "";
    status.className = "status-camera" + (texto && tipo ? " aviso aviso-" + tipo : "");
  }

  function definirModo(novo) {
    modo = novo;
    raiz.querySelectorAll(".aba").forEach(function (aba) {
      aba.setAttribute("aria-selected", aba.dataset.modo === modo ? "true" : "false");
    });
    acoesFace.hidden = modo !== "face";
    acoesQr.hidden = modo !== "qr";
    moldura.className = modo === "qr" ? "moldura moldura-qr" : "moldura";
    avisar("");
    agendarQr();
  }

  async function abrirCamera() {
    aoVivo = false;
    if (!window.PopCamera.suportaAoVivo()) {
      video.hidden = true;
      espera.hidden = false;
      espera.textContent = "Toque em “Abrir câmera do celular” para tirar a foto.";
      return;
    }
    video.hidden = false;
    espera.hidden = false;
    espera.textContent = "Abrindo a câmera…";
    try {
      await window.PopCamera.iniciar(video, modoCamera);
      espera.hidden = true;
      aoVivo = true;
      agendarQr();
    } catch (erro) {
      window.PopCamera.parar(video);
      video.hidden = true;
      espera.textContent = window.PopCamera.mensagemDeErro(erro);
    }
  }

  function agendarQr() {
    clearTimeout(timerQr);
    if (modo === "qr" && aoVivo && !saindo) timerQr = setTimeout(lerQr, INTERVALO_QR);
  }

  async function lerQr() {
    if (ocupado || modo !== "qr" || saindo) { agendarQr(); return; }
    try {
      var blob = await window.PopCamera.capturar(video);
      await enviar(blob, "qr", true);
    } catch (e) { /* câmera ainda abrindo: tenta de novo */ }
    agendarQr();
  }

  function sair(url) {
    saindo = true;
    clearTimeout(timerQr);
    window.PopCamera.parar(video);
    window.location.href = url;
  }

  async function enviar(blob, modoEnvio, silencioso) {
    ocupado = true;
    var dados = new FormData();
    dados.append("foto", blob, "captura.jpg");
    dados.append("modo", modoEnvio);
    if (!silencioso) avisar(modoEnvio === "face" ? "Procurando a pessoa…" : "Lendo o QR…");
    var resposta = await Pop.enviar(raiz.dataset.url, dados);
    ocupado = false;
    var corpo = resposta.corpo || {};
    switch (corpo.resultado) {
      case "identificado":
      case "conferir":
        sair(corpo.url);
        return;
      case "sem_qr":
        if (!silencioso) avisar("Nenhum QR encontrado. Aproxime a credencial da câmera.", "warning");
        return;
      case "nao_encontrado":
        avisar(corpo.erro, "warning");
        return;
      case "indisponivel":
        avisar(corpo.erro, "warning");
        definirModo("qr");
        avisar(corpo.erro, "warning");
        return;
      default:
        avisar(corpo.erro || "Não foi possível identificar. Tente de novo.", "error");
    }
  }

  async function identificarPeloRosto(botao) {
    if (ocupado) return;
    botao.disabled = true;
    try {
      await enviar(await window.PopCamera.capturar(video), "face", false);
    } catch (erro) {
      avisar(erro.message, "error");
    }
    botao.disabled = false;
  }

  raiz.addEventListener("click", function (evento) {
    var alvo = evento.target.closest("[data-acao], .aba");
    if (!alvo) return;
    if (alvo.classList.contains("aba")) { definirModo(alvo.dataset.modo); return; }
    switch (alvo.dataset.acao) {
      case "identificar": identificarPeloRosto(alvo); break;
      case "trocar-camera":
        modoCamera = modoCamera === "environment" ? "user" : "environment";
        abrirCamera();
        break;
    }
  });

  arquivo.addEventListener("change", async function () {
    var escolhido = arquivo.files && arquivo.files[0];
    arquivo.value = "";
    if (!escolhido) return;
    try {
      var blob = await window.PopCamera.reduzirArquivo(escolhido, modo === "qr" ? 1280 : undefined);
      await enviar(blob, modo, false);
    } catch (erro) {
      avisar("Não foi possível abrir a foto. Tente de novo.", "error");
    }
  });

  window.addEventListener("pagehide", function () { window.PopCamera.parar(video); });

  definirModo(modo);
  abrirCamera();
})();

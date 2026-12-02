/* Credenciamento pelo celular (UC-06): termo, foto, dados, triagem e pronto numa página só.
   Nada é gravado antes do fim (RNF-08: não sobra cadastro pela metade nem foto fora da cifra). */
(function () {
  "use strict";

  var form = document.getElementById("credenciamento");
  if (!form) return;

  var status = document.getElementById("status");
  var video = document.getElementById("video");
  var previa = document.getElementById("previa");
  var espera = document.getElementById("camera-espera");
  var statusFoto = document.getElementById("status-foto");
  var acoesAoVivo = document.getElementById("acoes-ao-vivo");
  var acoesPrevia = document.getElementById("acoes-previa");
  var areaCamera = document.getElementById("area-camera");
  var cartaoParecido = document.getElementById("parecido");
  var arquivoFoto = document.getElementById("arquivo-foto");
  var botaoConcluir = document.getElementById("concluir");

  var estado = {
    etapa: "termo",
    consentiu: null,      // true = aceitou a foto; false = não quer foto
    fotoTirada: null,     // Blob da última foto tirada, ainda não conferida
    foto: null,           // Blob conferido pelo servidor, enviado no fim
    parecidos: [],
    indice: 0,
    descartados: [],
    modoCamera: "environment",
    enviando: false,
  };

  /* ---------- Etapas ---------- */

  function irPara(etapa) {
    if (estado.etapa === "foto" && etapa !== "foto") window.PopCamera.parar(video);
    estado.etapa = etapa;
    form.querySelectorAll(".etapa").forEach(function (secao) {
      secao.hidden = secao.dataset.etapa !== etapa;
    });
    Pop.mostrar(status, "");
    var titulo = form.querySelector('.etapa[data-etapa="' + etapa + '"] h1');
    if (titulo) titulo.focus();
    window.scrollTo(0, 0);
    if (etapa === "foto") abrirFoto();
  }

  function voltar() {
    var anterior = { foto: "termo", dados: estado.consentiu ? "foto" : "termo", triagem: "dados" }[estado.etapa];
    if (anterior) irPara(anterior);
  }

  /* ---------- Foto ---------- */

  function avisarFoto(texto, tipo) {
    statusFoto.textContent = texto || "";
    statusFoto.className = "status-camera" + (texto && tipo ? " aviso aviso-" + tipo : "");
  }

  function mostrarPrevia(blob) {
    estado.fotoTirada = blob;
    if (previa.src) URL.revokeObjectURL(previa.src);
    previa.src = URL.createObjectURL(blob);
    previa.hidden = false;
    video.hidden = true;
    espera.hidden = true;
    acoesAoVivo.hidden = true;
    acoesPrevia.hidden = false;
    avisarFoto("");
  }

  async function abrirFoto() {
    areaCamera.hidden = false;
    cartaoParecido.hidden = true;
    previa.hidden = true;
    acoesPrevia.hidden = true;
    avisarFoto("");
    if (!window.PopCamera.suportaAoVivo()) {
      // E3: sem HTTPS ou sem câmera no navegador, fica a câmera nativa do celular.
      video.hidden = true;
      acoesAoVivo.hidden = true;
      espera.hidden = false;
      espera.textContent = "Toque em “Abrir câmera do celular” para tirar a foto.";
      return;
    }
    video.hidden = false;
    acoesAoVivo.hidden = false;
    espera.hidden = false;
    espera.textContent = "Abrindo a câmera…";
    try {
      await window.PopCamera.iniciar(video, estado.modoCamera);
      espera.hidden = true;
    } catch (erro) {
      window.PopCamera.parar(video);
      video.hidden = true;
      acoesAoVivo.hidden = true;
      espera.textContent = window.PopCamera.mensagemDeErro(erro);
    }
  }

  async function tirar() {
    try {
      mostrarPrevia(await window.PopCamera.capturar(video));
      window.PopCamera.parar(video);
    } catch (erro) {
      avisarFoto(erro.message, "error");
    }
  }

  async function usarFoto() {
    if (!estado.fotoTirada) return;
    var dados = new FormData();
    dados.append("foto", estado.fotoTirada, "foto.jpg");
    travar(acoesPrevia, true);
    avisarFoto("Conferindo a foto…");
    var resposta = await Pop.enviar(form.dataset.checarUrl, dados);
    travar(acoesPrevia, false);
    avisarFoto("");

    if (resposta.ok) {
      estado.parecidos = resposta.corpo.parecidos || [];
      estado.indice = 0;
      estado.descartados = [];
      if (estado.parecidos.length) {
        mostrarParecido();
      } else {
        estado.foto = estado.fotoTirada;
        irPara("dados");
      }
      return;
    }
    estado.foto = null;
    if (resposta.status === 422 || resposta.status === 413) {
      // E1: sem rosto na foto. Volta para a câmera.
      tirarOutra(resposta.corpo.erro);
    } else {
      // E2 (503): reconhecimento indisponível. O credenciamento não para: "Seguir sem foto".
      avisarFoto(resposta.corpo.erro, "warning");
    }
  }

  function tirarOutra(mensagem) {
    estado.fotoTirada = null;
    abrirFoto().then(function () {
      if (mensagem) avisarFoto(mensagem, "error");
    });
  }

  function mostrarParecido() {
    var p = estado.parecidos[estado.indice];
    areaCamera.hidden = true;
    cartaoParecido.hidden = false;
    document.getElementById("parecido-foto").src = p.foto_url;
    document.getElementById("parecido-nome").textContent = p.nome;
    document.getElementById("parecido-credencial").textContent = p.credencial;
    var selo = document.getElementById("parecido-prioridade");
    selo.textContent = p.prioridade ? "Prioridade: " + p.prioridade : "";
    selo.hidden = !p.prioridade;
    cartaoParecido.querySelector("button").focus();
  }

  async function mesmaPessoa() {
    var p = estado.parecidos[estado.indice];
    travar(cartaoParecido, true);
    var url = form.dataset.mesmaUrl.replace(/0\/$/, p.id + "/");
    var resposta = await Pop.enviar(url);
    if (resposta.ok) {
      window.location.href = resposta.corpo.pronto_url;
      return;
    }
    travar(cartaoParecido, false);
    Pop.mostrar(status, resposta.corpo.erro, "error");
  }

  function outraPessoa() {
    estado.descartados.push(estado.parecidos[estado.indice].id);
    estado.indice += 1;
    if (estado.indice < estado.parecidos.length) {
      mostrarParecido();
    } else {
      estado.foto = estado.fotoTirada;
      irPara("dados");
    }
  }

  /* ---------- Dados e envio ---------- */

  function limparErros() {
    form.querySelectorAll("[data-campo]").forEach(function (campo) {
      campo.classList.remove("campo-com-erro");
      var p = campo.querySelector(".erro-campo");
      if (p) { p.textContent = ""; p.hidden = true; }
    });
  }

  function mostrarErro(nome, mensagem) {
    var campo = form.querySelector('[data-campo="' + nome + '"]');
    if (!campo) {
      Pop.mostrar(status, mensagem, "error");
      return;
    }
    campo.classList.add("campo-com-erro");
    var p = campo.querySelector(".erro-campo");
    p.textContent = mensagem;
    p.hidden = false;
  }

  function irParaTriagem() {
    limparErros();
    var nome = document.getElementById("id_nome");
    if (!nome.value.trim()) {
      mostrarErro("nome", "Informe o nome.");
      nome.focus();
      return;
    }
    irPara("triagem");
  }

  async function concluir(evento) {
    evento.preventDefault();
    if (estado.enviando) return;  // toque duplo
    limparErros();
    var dados = new FormData(form);
    dados.append("consentiu", estado.consentiu ? "sim" : "nao");
    if (estado.consentiu && estado.foto) dados.append("foto", estado.foto, "foto.jpg");
    estado.descartados.forEach(function (id) { dados.append("parecidos_descartados", id); });

    estado.enviando = true;
    botaoConcluir.disabled = true;
    botaoConcluir.textContent = "Gravando…";
    var resposta = await Pop.enviar(form.dataset.enviarUrl, dados);
    if (resposta.ok) {
      window.location.href = resposta.corpo.pronto_url;
      return;
    }
    estado.enviando = false;
    botaoConcluir.disabled = false;
    botaoConcluir.textContent = "Concluir credenciamento";

    var corpo = resposta.corpo || {};
    if (corpo.erros) {
      // E4: volta para a etapa do campo, com a mensagem ao lado dele.
      var etapa = corpo.etapa || "dados";
      if (etapa === "foto") {
        estado.foto = null;
        irPara("foto");
      } else {
        irPara(etapa);
      }
      Object.keys(corpo.erros).forEach(function (campo) {
        var mensagem = corpo.erros[campo].map(function (e) { return e.message; }).join(" ");
        if (campo === "foto") avisarFoto(mensagem, "error");
        else mostrarErro(campo, mensagem);
      });
    } else {
      Pop.mostrar(status, corpo.erro || "Não foi possível gravar. Tente de novo.", "error");
    }
  }

  function travar(container, sim) {
    container.querySelectorAll("button").forEach(function (b) { b.disabled = sim; });
  }

  /* ---------- Eventos ---------- */

  form.addEventListener("click", function (evento) {
    var botao = evento.target.closest("[data-acao]");
    if (!botao || botao.disabled) return;
    switch (botao.dataset.acao) {
      case "aceitou": estado.consentiu = true; irPara("foto"); break;
      case "recusou": estado.consentiu = false; estado.foto = null; irPara("dados"); break;
      case "tirar": tirar(); break;
      case "trocar-camera":
        estado.modoCamera = estado.modoCamera === "environment" ? "user" : "environment";
        abrirFoto();
        break;
      case "usar-foto": usarFoto(); break;
      case "tirar-outra": tirarOutra(); break;
      case "mesma": mesmaPessoa(); break;
      case "outra": outraPessoa(); break;
      case "sem-foto": estado.foto = null; irPara("dados"); break;  // A3: consentiu, mas segue sem foto
      case "ir-triagem": irParaTriagem(); break;
      case "voltar": voltar(); break;
    }
  });

  arquivoFoto.addEventListener("change", async function () {
    var arquivo = arquivoFoto.files && arquivoFoto.files[0];
    arquivoFoto.value = "";
    if (!arquivo) return;
    try {
      window.PopCamera.parar(video);
      mostrarPrevia(await window.PopCamera.reduzirArquivo(arquivo));
    } catch (erro) {
      avisarFoto("Não foi possível abrir a foto. Tire outra.", "error");
    }
  });

  form.addEventListener("submit", concluir);

  // Enter no campo de dados avança em vez de enviar o formulário inteiro.
  form.querySelectorAll('[data-etapa="dados"] input').forEach(function (campo) {
    campo.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); irParaTriagem(); }
    });
  });
})();

/*
  PopRuaJud · telas do celular.

  As telas funcionam sem este arquivo (formulários comuns). Ele só deixa o
  uso mais rápido: reduz a foto antes de enviar, abre a câmera do computador
  na própria página, envia sozinho depois da foto, evita envio duplo e
  atualiza o painel em tempo real.
*/
(function () {
    "use strict";

    var LADO_MAXIMO = 1280; // px: o servidor não precisa de mais para rosto e QR
    var QUALIDADE = 0.85;
    var QUALIDADE_WEBCAM = 0.9; // a foto da webcam ainda passa pelo reduzir
    var INATIVIDADE = 14 * 60 * 1000; // o painel para de atualizar antes da sessão expirar (RNF-08)

    function texto(elemento, valor) {
        if (!elemento) return;
        if (elemento.dataset.original === undefined) elemento.dataset.original = elemento.textContent;
        elemento.textContent = valor;
    }

    function enviar(form) {
        if (form.requestSubmit) form.requestSubmit();
        else form.submit();
    }

    // ===== Foto: reduz no celular antes de enviar =====

    function reduzir(arquivo) {
        return new Promise(function (resolver) {
            if (!arquivo || !/^image\//.test(arquivo.type) || !window.URL || !window.HTMLCanvasElement) {
                resolver(arquivo);
                return;
            }
            var url = URL.createObjectURL(arquivo);
            var imagem = new Image();
            imagem.onload = function () {
                var largura = imagem.naturalWidth;
                var altura = imagem.naturalHeight;
                var escala = Math.min(1, LADO_MAXIMO / Math.max(largura, altura));
                var canvas = document.createElement("canvas");
                canvas.width = Math.round(largura * escala);
                canvas.height = Math.round(altura * escala);
                canvas.getContext("2d").drawImage(imagem, 0, 0, canvas.width, canvas.height);
                URL.revokeObjectURL(url);
                canvas.toBlob(function (blob) {
                    if (!blob || blob.size >= arquivo.size) {
                        resolver(arquivo);
                        return;
                    }
                    try {
                        resolver(new File([blob], "foto.jpg", { type: "image/jpeg", lastModified: Date.now() }));
                    } catch (erro) {
                        resolver(arquivo); // navegador sem o construtor File
                    }
                }, "image/jpeg", QUALIDADE);
            };
            imagem.onerror = function () {
                URL.revokeObjectURL(url);
                resolver(arquivo); // formato que o navegador não abre (ex.: HEIC): vai como está
            };
            imagem.src = url;
        });
    }

    function trocarArquivo(campo, arquivo) {
        try {
            var transferencia = new DataTransfer();
            transferencia.items.add(arquivo);
            campo.files = transferencia.files;
            return true;
        } catch (erro) {
            return false; // sem DataTransfer: envia a foto original
        }
    }

    function mostrarPrevia(rotulo, arquivo) {
        var previa = rotulo && rotulo.querySelector("[data-previa]");
        if (!previa || !window.URL) return;
        if (previa.dataset.url) URL.revokeObjectURL(previa.dataset.url);
        previa.dataset.url = URL.createObjectURL(arquivo);
        previa.src = previa.dataset.url;
        previa.hidden = false;
        rotulo.classList.add("pj-camera--com-foto");
    }

    document.addEventListener("change", function (evento) {
        var campo = evento.target;
        if (!(campo instanceof HTMLInputElement) || campo.type !== "file") return;
        var arquivo = campo.files && campo.files[0];
        if (!arquivo) return;
        var rotulo = campo.closest("label");
        var legenda = rotulo && rotulo.querySelector("[data-rotulo-camera]");
        var form = campo.form;
        var enviarSozinho = campo.hasAttribute("data-enviar-ao-escolher");
        texto(legenda, "Preparando a foto…");
        if (enviarSozinho && form) form.classList.add("pj-enviando");
        var pronto = campo.hasAttribute("data-reduzir") ? reduzir(arquivo) : Promise.resolve(arquivo);
        pronto.then(function (final) {
            if (final !== arquivo) trocarArquivo(campo, final);
            mostrarPrevia(rotulo, final);
            if (enviarSozinho && form) {
                texto(legenda, "Conferindo…");
                enviar(form);
            } else {
                var comMouse = window.matchMedia && window.matchMedia("(pointer: fine)").matches;
                texto(legenda, "Foto pronta · " + (comMouse ? "clique" : "toque") + " para tirar outra");
            }
        });
    });

    // ===== Foto no computador: câmera ao vivo (webcam) =====
    //
    // No celular, o campo de foto abre o app de câmera (atributo capture). No
    // computador, o navegador ignora o capture e abre o seletor de arquivos.
    // Por isso, com mouse e câmera liberada, o clique no campo abre aqui uma
    // janela com a webcam. A foto tirada entra no mesmo campo e dispara o
    // "change": daí segue o caminho de sempre (reduzir, prévia e envio
    // automático no posto). O navegador só libera a câmera em HTTPS ou em
    // localhost; fora disso, e no celular, o campo continua como antes.

    var webcam = null; // janela aberta agora (uma por vez)
    var seletorLiberado = null; // campo cujo próximo clique abre o seletor de arquivos
    var temCamera = null; // null: ainda não se sabe; false: o computador não tem câmera

    function podeUsarWebcam() {
        return temCamera !== false &&
            !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia) &&
            typeof HTMLDialogElement === "function" &&
            !!window.matchMedia && window.matchMedia("(pointer: fine)").matches;
    }

    // Computador sem câmera (comum no desktop de escritório): o campo segue
    // abrindo o seletor de arquivos. A lista de aparelhos não pede permissão
    // e, mesmo antes dela, já mostra se existe alguma câmera.
    function procurarCamera() {
        navigator.mediaDevices.enumerateDevices().then(function (aparelhos) {
            temCamera = aparelhos.some(function (aparelho) {
                return aparelho.kind === "videoinput";
            });
        }, function () {
            temCamera = null; // não deu para saber: tenta abrir a janela
        });
    }

    function campoDeFoto(alvo) {
        var rotulo = alvo instanceof Element ? alvo.closest(".pj-camera") : null;
        var campo = rotulo && rotulo.querySelector('input[type="file"]');
        return campo && !campo.disabled ? campo : null;
    }

    function ehCampoDeQr(campo) {
        var modo = campo.form && campo.form.querySelector('input[name="modo"]');
        return !!modo && modo.value === "qr";
    }

    // Texto do cartão da foto, sem os avisos que o change põe no lugar ("Preparando a foto…").
    function textoDoCartao(rotulo, seletor) {
        var elemento = rotulo && rotulo.querySelector(seletor);
        if (!elemento) return "";
        var valor = elemento.dataset.original !== undefined ? elemento.dataset.original : elemento.textContent;
        return valor.trim();
    }

    function criar(tag, classe, conteudo) {
        var novo = document.createElement(tag);
        if (classe) novo.className = classe;
        if (conteudo) novo.textContent = conteudo;
        if (tag === "button") novo.type = "button";
        return novo;
    }

    function montarJanela(campo) {
        var rotulo = campo.closest(".pj-camera");
        var qr = ehCampoDeQr(campo);

        var dialogo = criar("dialog", "pj-webcam");
        dialogo.setAttribute("role", "dialog"); // já é o papel do <dialog>; fica explícito
        dialogo.setAttribute("aria-modal", "true");
        dialogo.setAttribute("aria-labelledby", "pj-webcam-titulo");
        dialogo.setAttribute("aria-describedby", "pj-webcam-dica");

        var titulo = criar("h2", "pj-webcam-titulo", textoDoCartao(rotulo, "[data-rotulo-camera]") || "Tirar foto");
        titulo.id = "pj-webcam-titulo";

        // A webcam de notebook tem foco fixo: colado na lente, o QR sai borrado e não é lido.
        var dica = criar("p", "pj-webcam-dica", qr
            ? "Segure a credencial a um palmo da câmera, parada e sem reflexo."
            : textoDoCartao(rotulo, ".pj-camera-texto small") || "Deixe o rosto de frente para a câmera.");
        dica.id = "pj-webcam-dica";

        // O rosto aparece como num espelho, que é o jeito natural de se ajeitar.
        // O QR não: assim a prévia mostra a credencial como ela vai sair na foto.
        var quadro = criar("div", "pj-webcam-quadro");
        var video = criar("video", qr ? "pj-webcam-video" : "pj-webcam-video pj-webcam-video--espelho");
        video.muted = true;
        video.autoplay = true;
        video.setAttribute("playsinline", "");
        video.setAttribute("disablepictureinpicture", "");
        quadro.appendChild(video);

        var aviso = criar("p", "pj-webcam-aviso", "Ligando a câmera… Se o navegador perguntar, permita o uso da câmera.");
        aviso.setAttribute("role", "status");

        var acoes = criar("div", "pj-webcam-acoes");
        var arquivo = criar("button", "pj-botao-secundario pj-webcam-arquivo", "Escolher um arquivo");
        var cancelar = criar("button", "pj-botao-secundario", "Cancelar");
        var tirar = criar("button", "pj-botao-primario", "Tirar foto");
        tirar.setAttribute("aria-disabled", "true"); // até a imagem chegar; continua focável
        [arquivo, cancelar, tirar].forEach(function (botao) {
            acoes.appendChild(botao);
        });

        [titulo, dica, quadro, aviso, acoes].forEach(function (parte) {
            dialogo.appendChild(parte);
        });

        return {
            campo: campo,
            dialogo: dialogo,
            quadro: quadro,
            video: video,
            aviso: aviso,
            arquivo: arquivo,
            cancelar: cancelar,
            tirar: tirar,
            stream: null,
            pronta: false, // já chegou imagem: dá para tirar a foto
            ocupada: false // gerando o arquivo da foto
        };
    }

    function abrirWebcam(campo) {
        var sessao = montarJanela(campo);
        sessao.tirar.addEventListener("click", function () {
            tirarFoto(sessao);
        });
        sessao.cancelar.addEventListener("click", function () {
            fecharWebcam(sessao);
        });
        sessao.arquivo.addEventListener("click", function () {
            fecharWebcam(sessao);
            abrirSeletor(campo);
        });
        // O Esc fecha o <dialog> sozinho; o "close" desliga a câmera e devolve o foco.
        sessao.dialogo.addEventListener("close", function () {
            fecharWebcam(sessao);
        });

        document.body.appendChild(sessao.dialogo);
        try {
            sessao.dialogo.showModal();
        } catch (erro) {
            sessao.dialogo.remove();
            abrirSeletor(campo); // sem a janela, fica como antes
            return;
        }
        webcam = sessao;
        sessao.tirar.focus();
        ligarCamera(sessao);
    }

    function ligarCamera(sessao) {
        navigator.mediaDevices.getUserMedia({
            audio: false,
            // HD basta para o rosto e o QR. "ideal" não exige: a câmera manda o que tiver.
            video: { width: { ideal: 1280 }, height: { ideal: 720 } }
        }).then(function (stream) {
            if (webcam !== sessao) {
                // A janela fechou antes de a câmera ligar: solta a câmera na hora.
                stream.getTracks().forEach(function (trilha) {
                    trilha.stop();
                });
                return;
            }
            sessao.stream = stream;
            var trilha = stream.getVideoTracks()[0];
            var ajustes = trilha && trilha.getSettings ? trilha.getSettings() : {};
            // Câmera virada para fora (tablet, câmera de documentos): espelho não faz sentido.
            if (ajustes.facingMode === "environment") sessao.video.classList.remove("pj-webcam-video--espelho");
            if (trilha) {
                trilha.addEventListener("ended", function () {
                    // Cabo solto, câmera desligada no sistema ou tomada por outro programa.
                    if (webcam === sessao && sessao.stream === stream && !sessao.ocupada) {
                        mostrarFalha(sessao, "A câmera desligou. Escolha um arquivo ou tente de novo.");
                    }
                });
            }
            sessao.video.addEventListener("loadeddata", function () {
                cameraPronta(sessao);
            });
            sessao.video.addEventListener("playing", function () {
                cameraPronta(sessao);
            });
            sessao.video.srcObject = stream;
            var tocando = sessao.video.play();
            if (tocando && tocando.catch) tocando.catch(function () {}); // fechar antes de tocar rejeita o play(): não é erro
        }).catch(function (erro) {
            if (webcam === sessao) mostrarFalha(sessao, mensagemDaCamera(erro));
        });
    }

    function cameraPronta(sessao) {
        if (webcam !== sessao || sessao.pronta || !sessao.stream || !sessao.video.videoWidth) return;
        sessao.pronta = true;
        sessao.tirar.removeAttribute("aria-disabled");
        sessao.aviso.textContent = "Câmera ligada.";
    }

    function mensagemDaCamera(erro) {
        switch (erro && erro.name) {
            case "NotAllowedError":
            case "PermissionDeniedError":
            case "SecurityError":
                return "O navegador não liberou a câmera. Para liberar, clique no ícone da câmera na barra de endereço. Ou escolha um arquivo.";
            case "NotFoundError":
            case "DevicesNotFoundError":
            case "OverconstrainedError":
                return "Nenhuma câmera encontrada neste computador. Escolha um arquivo.";
            case "NotReadableError":
            case "TrackStartError":
            case "AbortError":
                return "A câmera está em uso por outro programa. Feche esse programa e tente de novo, ou escolha um arquivo.";
            default:
                return "Não foi possível ligar a câmera. Escolha um arquivo.";
        }
    }

    // Sem câmera, a janela fica só com o aviso e "Escolher um arquivo" vira a ação principal.
    function mostrarFalha(sessao, mensagem) {
        desligarCamera(sessao);
        sessao.ocupada = false;
        sessao.quadro.hidden = true;
        sessao.tirar.hidden = true;
        sessao.aviso.textContent = mensagem;
        sessao.aviso.classList.add("pj-alerta", "pj-alerta--erro");
        sessao.arquivo.classList.remove("pj-botao-secundario");
        sessao.arquivo.classList.add("pj-botao-primario");
        sessao.arquivo.focus();
    }

    function tirarFoto(sessao) {
        if (webcam !== sessao || !sessao.pronta || sessao.ocupada) return;
        var video = sessao.video;
        var canvas = document.createElement("canvas");
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        // O quadro sai como a câmera vê: o espelho é só da prévia (o QR espelhado não é lido).
        canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
        sessao.ocupada = true;
        sessao.tirar.setAttribute("aria-disabled", "true");
        canvas.toBlob(function (blob) {
            if (webcam !== sessao) return; // a janela fechou enquanto a foto era gerada
            var arquivo = null;
            try {
                if (blob) arquivo = new File([blob], "foto.jpg", { type: "image/jpeg", lastModified: Date.now() });
            } catch (erro) {
                arquivo = null; // navegador sem o construtor File
            }
            if (!arquivo || !trocarArquivo(sessao.campo, arquivo)) {
                mostrarFalha(sessao, "Não deu para usar a foto da câmera neste navegador. Escolha um arquivo.");
                return;
            }
            fecharWebcam(sessao);
            // O mesmo caminho de quem escolhe um arquivo: reduzir, prévia e, no posto, envio automático.
            sessao.campo.dispatchEvent(new Event("change", { bubbles: true }));
        }, "image/jpeg", QUALIDADE_WEBCAM);
    }

    function desligarCamera(sessao) {
        sessao.pronta = false;
        if (sessao.stream) {
            sessao.stream.getTracks().forEach(function (trilha) {
                trilha.stop();
            });
            sessao.stream = null;
        }
        sessao.video.srcObject = null;
    }

    // Vale para todos os jeitos de fechar: foto tirada, Cancelar, Esc e "Escolher um arquivo".
    function fecharWebcam(sessao) {
        if (webcam !== sessao) return; // já fechou
        webcam = null;
        desligarCamera(sessao);
        if (sessao.dialogo.open) sessao.dialogo.close();
        sessao.dialogo.remove();
        sessao.campo.focus();
    }

    // Abre o seletor de arquivos do navegador sem cair de novo na janela da
    // webcam. Precisa rodar dentro do clique da pessoa, senão o navegador não abre.
    function abrirSeletor(campo) {
        seletorLiberado = campo;
        try {
            campo.click();
        } finally {
            seletorLiberado = null;
        }
    }

    // Na fase de captura, para decidir antes de o navegador abrir o seletor de
    // arquivos. Pega também o teclado: Enter e espaço no campo viram clique.
    document.addEventListener("click", function (evento) {
        var campo = campoDeFoto(evento.target);
        if (!campo || campo === seletorLiberado || !podeUsarWebcam()) return;
        evento.preventDefault(); // não abre o seletor de arquivos
        if (webcam || (campo.form && campo.form.dataset.enviando)) return; // já aberta, ou a foto anterior já está indo
        abrirWebcam(campo);
    }, true);

    // Saindo da página com a janela aberta: desliga a câmera.
    window.addEventListener("pagehide", function () {
        if (webcam) fecharWebcam(webcam);
    });

    // ===== Formulários: sem envio duplo =====

    document.addEventListener("submit", function (evento) {
        var form = evento.target;
        if (!form.hasAttribute("data-sem-duplo-envio")) return;
        if (form.dataset.enviando) {
            evento.preventDefault();
            return;
        }
        form.dataset.enviando = "1";
        form.classList.add("pj-enviando");
        // Desabilita depois que o navegador montou os dados: o botão clicado ainda vai junto.
        window.setTimeout(function () {
            form.querySelectorAll('button[type="submit"], button:not([type])').forEach(function (botao) {
                botao.disabled = true;
            });
        }, 0);
    });

    // Voltar no navegador restaura a página da memória: destrava tudo.
    window.addEventListener("pageshow", function (evento) {
        if (!evento.persisted) return;
        document.querySelectorAll("form[data-enviando]").forEach(function (form) {
            delete form.dataset.enviando;
            form.classList.remove("pj-enviando");
            form.querySelectorAll("button:disabled").forEach(function (botao) {
                botao.disabled = false;
            });
        });
        document.querySelectorAll('input[type="file"]').forEach(limparFoto);
    });

    // ===== Atalhos simples =====

    document.addEventListener("click", function (evento) {
        if (evento.target.closest("[data-imprimir]")) window.print();
    });

    document.addEventListener("change", function (evento) {
        var campo = evento.target;
        if (campo.hasAttribute && campo.hasAttribute("data-enviar-ao-mudar") && campo.form) enviar(campo.form);
    });

    // ===== Painel em tempo real (RF-15) =====

    function painelAoVivo(painel) {
        var endereco = painel.getAttribute("data-atualizar");
        var segundos = Math.max(5, parseInt(painel.getAttribute("data-intervalo"), 10) || 15);
        var ultimoUso = Date.now();
        var buscando = false;
        var relogio = null;

        function aviso(mensagem, comBotao) {
            var linha = painel.querySelector(".pj-atualizado");
            if (!linha) return;
            linha.textContent = mensagem;
            if (comBotao) {
                var botao = document.createElement("button");
                botao.type = "button";
                botao.textContent = "Continuar atualizando";
                botao.addEventListener("click", function () {
                    ultimoUso = Date.now();
                    iniciar();
                    buscar();
                });
                linha.appendChild(botao);
            }
        }

        function parar() {
            if (relogio) window.clearInterval(relogio);
            relogio = null;
        }

        function iniciar() {
            parar();
            relogio = window.setInterval(buscar, segundos * 1000);
        }

        function buscar() {
            if (buscando || document.hidden) return;
            if (Date.now() - ultimoUso > INATIVIDADE) {
                parar();
                aviso("Atualização pausada por falta de uso.", true);
                return;
            }
            buscando = true;
            painel.setAttribute("aria-busy", "true");
            fetch(endereco, { credentials: "same-origin", cache: "no-store" })
                .then(function (resposta) {
                    // Sessão expirada: o servidor manda para o login em vez do painel.
                    if (resposta.redirected) throw new Error("sessao");
                    if (!resposta.ok) throw new Error("http");
                    return resposta.text();
                })
                .then(function (html) {
                    painel.innerHTML = html;
                })
                .catch(function (erro) {
                    if (erro.message === "sessao") {
                        parar();
                        aviso("Sua sessão expirou. Recarregue a página para entrar de novo.");
                    } else {
                        aviso("Sem conexão com o servidor agora. Tentando de novo em " + segundos + " segundos…");
                    }
                })
                .then(function () {
                    buscando = false;
                    painel.removeAttribute("aria-busy");
                });
        }

        ["pointerdown", "keydown", "wheel", "touchstart"].forEach(function (tipo) {
            document.addEventListener(tipo, function () {
                ultimoUso = Date.now();
            }, { passive: true });
        });
        document.addEventListener("visibilitychange", function () {
            if (!document.hidden && relogio) buscar();
        });
        iniciar();
    }

    function iniciarTela() {
        document.querySelectorAll("[data-atualizar]").forEach(painelAoVivo);
        var midia = navigator.mediaDevices;
        if (document.querySelector(".pj-camera") && podeUsarWebcam() && midia.enumerateDevices) {
            procurarCamera();
            // Webcam ligada no cabo depois de abrir a página: passa a valer sem recarregar.
            if (midia.addEventListener) midia.addEventListener("devicechange", procurarCamera);
        }
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciarTela);
    else iniciarTela();
})();

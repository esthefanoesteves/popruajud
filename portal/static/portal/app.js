/*
  PopRuaJud · telas do celular.

  As telas funcionam sem este arquivo (formulários comuns). Ele só deixa o
  uso mais rápido: reduz a foto antes de enviar, envia sozinho depois da
  foto, evita envio duplo e atualiza o painel em tempo real.
*/
(function () {
    "use strict";

    var LADO_MAXIMO = 1280; // px: o servidor não precisa de mais para rosto e QR
    var QUALIDADE = 0.85;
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

    function limparFoto(campo) {
        var rotulo = campo.closest("label");
        campo.value = "";
        if (!rotulo) return;
        rotulo.classList.remove("pj-camera--com-foto");
        var previa = rotulo.querySelector("[data-previa]");
        if (previa) {
            previa.hidden = true;
            previa.removeAttribute("src");
        }
        var legenda = rotulo.querySelector("[data-rotulo-camera]");
        if (legenda && legenda.dataset.original !== undefined) legenda.textContent = legenda.dataset.original;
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
                texto(legenda, "Foto pronta · toque para tirar outra");
            }
        });
    });

    // ===== Consentimento: a foto só aparece para quem aceitou (RF-04) =====

    function atualizarConsentimento() {
        var bloco = document.querySelector("[data-foto]");
        if (!bloco) return;
        var marcado = document.querySelector('input[name="consentimento"]:checked');
        var aceitou = marcado && marcado.value === "sim";
        bloco.hidden = !aceitou;
        if (!aceitou) {
            var campo = bloco.querySelector('input[type="file"]');
            if (campo && campo.value) limparFoto(campo); // a foto de quem recusou não sai do celular
        }
    }

    document.addEventListener("change", function (evento) {
        if (evento.target.name === "consentimento") atualizarConsentimento();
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
        atualizarConsentimento();
        document.querySelectorAll("[data-atualizar]").forEach(painelAoVivo);
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciarTela);
    else iniciarTela();
})();

"""Teste de ponta a ponta no Chrome com câmera falsa e os modelos faciais reais.

Roda o ciclo completo dos critérios de aceite e tira os prints das telas (item 3.g).
Uso: python e2e.py <url base> <senha dos operadores> <pasta das câmeras .y4m> <pasta dos prints>
"""

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE, SENHA, CAMERAS, PRINTS = sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
PRINTS.mkdir(parents=True, exist_ok=True)
AQUI = Path(__file__).parent
CELULAR = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
               locale="pt-BR", timezone_id="America/Sao_Paulo")
COMPUTADOR = dict(viewport={"width": 1366, "height": 900}, locale="pt-BR", timezone_id="America/Sao_Paulo")

resultados = []
erros_js = []
externos = []  # pedidos para fora do servidor local: devem ser zero (critério "sem internet")


def registrar(cenario, ok, detalhe=""):
    resultados.append({"cenario": cenario, "ok": bool(ok), "detalhe": detalhe})
    print(("OK   " if ok else "FALHA") + f" {cenario} {detalhe}", flush=True)


def abrir(p, camera=None, **contexto):
    argumentos = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]
    if camera:
        argumentos.append(f"--use-file-for-fake-video-capture={camera}")
    navegador = p.chromium.launch(channel="chrome", headless=True, args=argumentos)
    # No servidor do evento, o HTTPS usa o certificado próprio do Caddy, que esta máquina não conhece.
    ctx = navegador.new_context(ignore_https_errors=BASE.startswith("https://"), **(contexto or CELULAR))
    ctx.grant_permissions(["camera"], origin=BASE)

    def so_local(rota):
        if rota.request.url.startswith(BASE) or rota.request.url.startswith(("data:", "blob:")):
            rota.continue_()
        else:
            externos.append(rota.request.url)
            rota.abort()

    ctx.route("**/*", so_local)
    pagina = ctx.new_page()
    pagina.on("console", lambda m: erros_js.append(f"{m.type}: {m.text}") if m.type == "error" else None)
    pagina.on("pageerror", lambda e: erros_js.append(f"pageerror: {e}"))
    return navegador, pagina


def print_(pagina, nome, cheia=True):
    pagina.screenshot(path=str(PRINTS / f"{nome}.png"), full_page=cheia)


def entrar(pagina, usuario):
    pagina.goto(BASE + "/entrar/")
    pagina.fill("#id_username", usuario)
    pagina.fill("#id_password", SENHA)
    pagina.get_by_role("button", name="Entrar").click()
    pagina.wait_for_load_state("networkidle")


def escolher_posto(pagina, nome):
    pagina.goto(BASE + "/posto/?trocar=1")
    pagina.get_by_role("button", name=re.compile(re.escape(nome))).first.click()
    pagina.wait_for_load_state("networkidle")


def esperar_camera(pagina):
    pagina.wait_for_selector("#camera-espera", state="hidden", timeout=15000)
    pagina.wait_for_function("document.querySelector('video').videoWidth > 0", timeout=15000)
    time.sleep(0.6)


def credenciar(pagina, nome, com_foto=True, nome_social="", prioridade=None, servicos=(), prints=None):
    prints = prints or {}
    pagina.goto(BASE + "/credenciamento/")
    if "termo" in prints:
        print_(pagina, prints["termo"])
    if not com_foto:
        pagina.get_by_role("button", name="Não quer foto").click()
    else:
        pagina.get_by_role("button", name="Aceitou a foto").click()
        esperar_camera(pagina)
        if "camera" in prints:
            print_(pagina, prints["camera"])
        pagina.get_by_role("button", name="Tirar foto").click()
        pagina.wait_for_selector("#previa", state="visible")
        if "previa" in prints:
            print_(pagina, prints["previa"])
        pagina.get_by_role("button", name="Usar esta foto").click()
        pagina.wait_for_selector('[data-etapa="dados"]:not([hidden]), #parecido:not([hidden])', timeout=15000)
        if pagina.locator("#parecido").is_visible():
            return "parecido"
    pagina.fill("#id_nome", nome)
    if nome_social:
        pagina.fill("#id_nome_social", nome_social)
    if "dados" in prints:
        print_(pagina, prints["dados"])
    pagina.get_by_role("button", name="Continuar").click()
    if prioridade:
        pagina.get_by_label(prioridade).check()
    for servico in servicos:
        pagina.locator(".opcao", has_text=servico).first.locator("input").check()
    if "triagem" in prints:
        print_(pagina, prints["triagem"])
    pagina.get_by_role("button", name="Concluir credenciamento").click()
    pagina.wait_for_url("**/credenciamento/pronto/", timeout=15000)
    if "pronto" in prints:
        print_(pagina, prints["pronto"])
    return pagina.locator(".numero-credencial").inner_text()


def identificar_rosto(pagina):
    esperar_camera(pagina)
    pagina.get_by_role("button", name="Identificar pelo rosto").click()
    pagina.wait_for_url(re.compile(r".*/atender/(pessoa|conferir)/.*|.*/atender/(pessoa|conferir)/$"), timeout=15000)
    return pagina.url


def proxima(pagina):
    pagina.get_by_role("button", name="Próxima pessoa").click()
    pagina.wait_for_url("**/atender/")


with sync_playwright() as p:
    # 0. Login
    nav, pg = abrir(p)
    pg.goto(BASE + "/")
    registrar("sem login vai para /entrar/", "/entrar/" in pg.url)
    print_(pg, "00-entrar")
    nav.close()

    # 1. Credenciamento com foto (rosto 1): termo, câmera, prévia, dados, triagem, pronto
    nav, pg = abrir(p, CAMERAS / "rosto1.y4m")
    entrar(pg, "credenciador")
    print_(pg, "01-escolher-posto")
    escolher_posto(pg, "Credenciamento 1")
    numero = credenciar(pg, "Maria Aparecida dos Santos", nome_social="Cida", prioridade="Pessoa idosa",
                        servicos=["CPF", "RG"], prints={"termo": "02-termo", "camera": "03-camera", "previa": "04-previa",
                                                       "dados": "05-dados", "triagem": "06-triagem", "pronto": "07-pronto"})
    registrar("credenciar com foto", numero == "0001", f"credencial {numero}")
    registrar("pronto mostra nome social e prioridade",
              "Cida" in pg.content() and "Pessoa idosa" in pg.content() and "Foto registrada" in pg.content())

    # 2. Mesma pessoa de novo: a checagem acha o parecido e o credenciador confirma
    resultado = credenciar(pg, "Maria de novo")
    registrar("checagem acha a mesma pessoa", resultado == "parecido")
    if resultado == "parecido":
        expect(pg.locator("#parecido-nome")).to_have_text("Cida")
        pg.wait_for_function("document.getElementById('parecido-foto').naturalWidth > 0")
        print_(pg, "08-parecido")
        pg.get_by_role("button", name="É a mesma pessoa").click()
        pg.wait_for_url("**/credenciamento/pronto/")
        print_(pg, "09-ja-credenciada")
        registrar("mesma pessoa não cria outra credencial", "já tinha credencial" in pg.content() and "0001" in pg.content())
    nav.close()

    # 3. Outra pessoa com foto (rosto 2)
    nav, pg = abrir(p, CAMERAS / "rosto2.y4m")
    entrar(pg, "credenciador")
    escolher_posto(pg, "Credenciamento 1")
    numero = credenciar(pg, "João Batista Ferreira", servicos=["Título de eleitor"])
    registrar("credenciar segunda pessoa com foto", numero == "0002", f"credencial {numero}")

    # 4. Sem foto: credencial QR para imprimir
    numero = credenciar(pg, "Pedro Henrique Lima", com_foto=False, servicos=["Carteira de trabalho"],
                        prints={"pronto": "10-pronto-sem-foto"})
    registrar("credenciar sem foto pede o QR", "Entregue a credencial QR" in pg.content(), f"credencial {numero}")
    pg.get_by_role("link", name="Imprimir credencial QR").click()
    pg.wait_for_load_state("networkidle")
    print_(pg, "11-credencial-cracha")
    pg.locator(".cracha-qr").screenshot(path=str(AQUI / "qr-pedro.png"))
    pg.get_by_role("link", name="Pulseira").click()
    pg.wait_for_load_state("networkidle")
    print_(pg, "12-credencial-pulseira")
    nav.close()
    subprocess.run([sys.executable, str(AQUI / "camera_falsa.py"), str(AQUI / "qr-pedro.png"),
                    str(CAMERAS / "qr-pedro.y4m"), "300"], check=True)

    # 5. Postos com o rosto 1 (variação menor e deslocada): Serviços, Alimentos e Roupas
    nav, pg = abrir(p, CAMERAS / "rosto1-menor.y4m")
    entrar(pg, "operador")
    print_(pg, "13-postos-operador")
    escolher_posto(pg, "Entrada de Serviços")
    esperar_camera(pg)
    print_(pg, "14-identificar")
    url = identificar_rosto(pg)
    registrar("rosto reconhecido em Serviços", url.endswith("/atender/pessoa/"), url)
    print_(pg, "15-servicos-pessoa")
    pg.locator(".botao-oferta", has_text="CPF").first.click()
    pg.wait_for_load_state("networkidle")
    registrar("atendimento registrado", "Atendimento registrado: CPF" in pg.content())
    print_(pg, "16-atendimento-registrado")
    proxima(pg)

    escolher_posto(pg, "Alimentos")
    identificar_rosto(pg)
    print_(pg, "17-alimentos-pessoa")
    pg.get_by_role("button", name="Entregar almoço").click()
    pg.wait_for_load_state("networkidle")
    registrar("almoço entregue", "Almoço entregue" in pg.content())
    print_(pg, "18-almoco-entregue")
    proxima(pg)
    identificar_rosto(pg)
    registrar("segunda retirada aparece bloqueada", "Almoço já retirado hoje" in pg.content()
              and pg.get_by_role("button", name="Entregar almoço").count() == 0)
    print_(pg, "19-segunda-retirada-bloqueada")
    proxima(pg)

    escolher_posto(pg, "Roupas")
    esperar_camera(pg)
    print_(pg, "20-roupas-estoque")
    identificar_rosto(pg)
    print_(pg, "21-roupas-pessoa")
    pg.locator(".linha-peca", has_text="Agasalho · M").locator("button").click()
    pg.wait_for_load_state("networkidle")
    registrar("roupa entregue com baixa no estoque", "Entregue: 1 peça de Agasalho M" in pg.content())
    print_(pg, "22-roupa-entregue")
    proxima(pg)

    pg.get_by_role("link", name="Registrar doação de roupas").click()
    pg.fill("#id_doador", "Paróquia São José")
    pg.fill("#id_tipo_peca", "bermuda")
    pg.fill("#id_tamanho", "g")
    pg.fill("#id_quantidade", "12")
    print_(pg, "23-doacao")
    pg.get_by_role("button", name="Registrar doação").click()
    pg.wait_for_load_state("networkidle")
    registrar("doação registrada e padronizada", "Doação registrada: 12 Bermuda G" in pg.content())

    escolher_posto(pg, "Alimentos")
    pg.get_by_role("link", name="Registrar recebimento de refeições").click()
    pg.fill("#id_fornecedor", "Bom Prato")
    pg.get_by_label("Café da manhã").check()
    pg.fill("#id_quantidade", "150")
    print_(pg, "24-recebimento")
    pg.get_by_role("button", name="Registrar recebimento").click()
    pg.wait_for_load_state("networkidle")
    registrar("recebimento registrado", "Recebimento registrado: 150" in pg.content())
    nav.close()

    # 6. Pessoa que não se credenciou (rosto 3): conferência do operador, sem decisão do algoritmo (RD-04)
    nav, pg = abrir(p, CAMERAS / "rosto3.y4m")
    entrar(pg, "operador")
    escolher_posto(pg, "Entrada de Serviços")
    url = identificar_rosto(pg) if True else ""
    if url.endswith("/atender/conferir/"):
        pg.wait_for_function("document.querySelector('.cartao-conferencia img').naturalWidth > 0")
        print_(pg, "25-conferencia")
        registrar("rosto não confirmado vai para a conferência", True)
        while "/atender/conferir/" in pg.url:
            pg.get_by_role("button", name="Não é").click()
            pg.wait_for_load_state("networkidle")
        registrar("'Não é' volta à leitura do QR", "modo=qr" in pg.url and "Ninguém confirmado" in pg.content())
        print_(pg, "26-conferencia-negada")
    else:
        mensagem = pg.locator("#status-ident").inner_text()
        registrar("rosto desconhecido não é aceito", "Ninguém parecido" in mensagem, mensagem)
        print_(pg, "25-ninguem-parecido")
    nav.close()

    # 7. Credencial QR lida pela câmera (pessoa sem foto)
    nav, pg = abrir(p, CAMERAS / "qr-pedro.y4m")
    entrar(pg, "operador")
    escolher_posto(pg, "Alimentos")
    esperar_camera(pg)
    pg.get_by_role("tab", name="Credencial QR").click()
    print_(pg, "27-leitura-qr")
    pg.wait_for_url("**/atender/pessoa/", timeout=20000)
    registrar("credencial QR identifica quem não tem foto", "Pedro" in pg.content())
    print_(pg, "28-qr-identificado")

    def pelo_qr():
        pg.goto(BASE + "/atender/?modo=qr")
        esperar_camera(pg)
        pg.wait_for_url("**/atender/pessoa/", timeout=20000)

    pg.get_by_role("button", name="Entregar almoço").click()
    pg.wait_for_load_state("networkidle")
    almoco = "Almoço entregue" in pg.content()
    proxima(pg)
    pelo_qr()
    bloqueio = "Almoço já retirado hoje" in pg.content()
    escolher_posto(pg, "Entrada de Serviços")
    pelo_qr()
    pg.locator(".botao-oferta", has_text="Carteira de trabalho").first.click()
    pg.wait_for_load_state("networkidle")
    atendimento = "Atendimento registrado: Carteira de trabalho" in pg.content()
    escolher_posto(pg, "Roupas")
    pelo_qr()
    pg.locator(".linha-peca", has_text="Camiseta · G").locator("button").click()
    pg.wait_for_load_state("networkidle")
    roupa = "Entregue: 1 peça de Camiseta G" in pg.content()
    registrar("ciclo completo pela credencial QR", almoco and bloqueio and atendimento and roupa,
              f"almoço={almoco} bloqueio={bloqueio} atendimento={atendimento} roupa={roupa}")
    nav.close()

    # 8. Coordenação no computador, com um dia de movimento fictício (ontem) para o painel ter números
    if len(sys.argv) > 5:
        subprocess.run(sys.argv[5].split("|") + ["dados_demo", "--senha", SENHA, "--movimento", "45"], check=True)
    nav, pg = abrir(p, None, **COMPUTADOR)
    pg.goto(BASE + "/admin/login/")
    pg.fill("#id_username", "coordenacao")
    pg.fill("#id_password", SENHA)
    pg.get_by_role("button", name=re.compile("Acessar|Entrar|Log in")).click()
    pg.wait_for_load_state("networkidle")
    registrar("coordenação entra no painel administrativo", "Acompanhamento do mutirão" in pg.content())
    print_(pg, "29-admin-inicio")
    pg.get_by_role("link", name="Painel em tempo real").click()
    pg.wait_for_load_state("networkidle")
    registrar("painel em tempo real abre", "Entregas por hora" in pg.content())
    print_(pg, "30a-painel-hoje")
    with pg.expect_navigation():
        pg.select_option("#dia", index=0)
    pg.wait_for_load_state("networkidle")
    registrar("painel mostra o dia anterior", "Entregas por hora" in pg.content())
    print_(pg, "30-painel")
    pg.locator(".coluna").nth(2).focus()
    print_(pg, "30b-painel-dica", cheia=False)
    pg.get_by_role("link", name="Relatório final do CNJ").first.click()
    pg.wait_for_load_state("networkidle")
    registrar("relatório do CNJ abre", "Total dos 15 indicadores" in pg.content())
    print_(pg, "31-relatorio")
    nav.close()

    nav, pg = abrir(p, None, color_scheme="dark", **COMPUTADOR)
    pg.goto(BASE + "/admin/login/")
    pg.fill("#id_username", "coordenacao")
    pg.fill("#id_password", SENHA)
    pg.get_by_role("button", name=re.compile("Acessar|Entrar|Log in")).click()
    pg.goto(BASE + "/admin/painel/")
    pg.wait_for_load_state("networkidle")
    with pg.expect_navigation():
        pg.select_option("#dia", index=0)
    pg.wait_for_load_state("networkidle")
    print_(pg, "32-painel-escuro")
    nav.close()

# O antivírus da máquina de teste (Kaspersky) injeta um script em toda página HTTP; não é do sistema.
ANTIVIRUS = "kaspersky-labs.com"
do_sistema = [u for u in externos if ANTIVIRUS not in u]
registrar("nenhum pedido do sistema para fora do servidor local", not do_sistema,
          f"{len(externos) - len(do_sistema)} pedidos do antivírus bloqueados" if externos else "")
erros_js = [e for e in erros_js if "ERR_FAILED" not in e or not externos]
(PRINTS / "resultado.json").write_text(json.dumps({"resultados": resultados, "erros_js": erros_js, "externos": externos},
                                                  ensure_ascii=False, indent=2), encoding="utf-8")
falhas = [r for r in resultados if not r["ok"]]
print(f"\n{len(resultados) - len(falhas)} de {len(resultados)} verificações OK; erros de JavaScript: {len(erros_js)}")
for erro in erros_js[:20]:
    print("  JS", erro)
sys.exit(1 if falhas else 0)

# PopRuaJud · Controle de Acesso

Credenciamento com reconhecimento facial pelo celular para liberar o acesso aos setores e controlar as entregas de alimentos e roupas nos mutirões Pop Rua Jud do TRF3 e da PRR3.

Trabalho de Laboratório de Engenharia de Software (IES301), FATEC-SP, 2026.2. Autor: Esthefano Guimarães Esteves.

## Stack

- Python 3.12+ com Django 5.2 LTS
- PostgreSQL (SQLite no desenvolvimento rápido)
- OpenCV para o rosto: YuNet detecta, SFace gera o modelo facial. Modelos abertos, sem custo de licença.
- Docker Compose para subir banco e aplicação juntos

## Como rodar no Windows

Pré-requisitos: Python 3.12+ (o instalador do [python.org](https://www.python.org/downloads/) já traz o comando `py`) e Git. No PowerShell:

```powershell
git clone https://github.com/esthefanoesteves/popruajud.git
cd popruajud
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
python scripts\baixar_modelos.py
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Abra http://localhost:8000 para ver as áreas de acesso e clique em **Entrar** com o usuário criado; o painel administrativo fica em http://localhost:8000/admin. Para ter dados nas telas, crie o [mutirão de teste](#mutirão-de-teste).

Da segunda vez em diante, abra o PowerShell na pasta do projeto e rode só:

```powershell
.venv\Scripts\Activate.ps1
python manage.py runserver
```

- Sem a venv ativa, `python` é o Python do Windows, que não tem Django. Ative a venv ou chame `.venv\Scripts\python.exe manage.py ...`.
- Se o PowerShell disser que a execução de scripts foi desabilitada, rode uma vez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` e ative a venv de novo.
- Com o Docker Desktop, os comandos de [Com Docker](#com-docker) valem no PowerShell. Só troque o `echo ... >> .env` por `Add-Content .env "DATABASE_URL=postgres://popruajud:popruajud@localhost:5432/popruajud"`, porque no Windows PowerShell o `>>` grava o `.env` em UTF-16 e o Django não lê a linha.

## Como rodar no Linux

Pré-requisitos: Python 3.12+ com `venv` (no Ubuntu/Debian: `sudo apt install python3-venv`) e Git.

```bash
git clone https://github.com/esthefanoesteves/popruajud.git
cd popruajud
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python scripts/baixar_modelos.py
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Abra http://localhost:8000 para ver as áreas de acesso e clique em **Entrar** com o usuário criado. Depois do login, cada área leva às telas do celular (veja [Telas do mutirão](#telas-do-mutirão)); o painel administrativo fica em http://localhost:8000/admin.

Sem `DATABASE_URL` no `.env`, o projeto usa SQLite (`db.sqlite3`).

### Com Docker

```bash
docker compose up --build
# em outro terminal
docker compose exec web python manage.py createsuperuser
```

Para rodar o Django fora do Docker usando só o PostgreSQL do Compose:

```bash
docker compose up -d db
echo "DATABASE_URL=postgres://popruajud:popruajud@localhost:5432/popruajud" >> .env
python manage.py migrate
```

## Como rodar no GitHub Codespaces

1. No GitHub, em **Code > Codespaces > Create codespace on main**.
2. No terminal do Codespace, prepare o ambiente:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt
   cp .env.example .env
   python scripts/baixar_modelos.py
   ```

3. Libere a URL pública do Codespace no `.env`. O endereço encaminhado é `https://<nome-do-codespace>-8000.app.github.dev`; sem estas linhas o Django recusa o host (erro 400) e o login do admin (erro CSRF 403). O `localhost` entra na lista porque, conforme o navegador, o Codespaces abre a página como `https://localhost:8000`:

   ```bash
   URL="https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}"
   sed -i "s|^DJANGO_ALLOWED_HOSTS=.*|DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}|" .env
   echo "DJANGO_CSRF_TRUSTED_ORIGINS=$URL,https://localhost:8000,http://localhost:8000" >> .env
   ```

4. Crie o banco e suba o servidor escutando em todas as interfaces:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver 0.0.0.0:8000
   ```

5. O VS Code avisa que a porta 8000 foi encaminhada. Clique em **Abrir no navegador** (ou abra a aba **Portas**). A página inicial mostra as áreas de acesso; o painel fica em `/admin`.

A porta encaminhada é privada por padrão: só abre logado na sua conta do GitHub. Para testar no celular, entre no GitHub pelo navegador do celular ou, na aba **Portas**, mude a visibilidade da porta 8000 para **Public** (qualquer pessoa com o link acessa; volte para **Private** ao terminar). A URL do Codespaces já é HTTPS.

O Docker também está disponível no Codespaces: `docker compose up --build` funciona igual ao Linux. Faça o passo 3 antes, porque o container lê o mesmo `.env` (a pasta do projeto é montada em `/app`).

## Testes

Com o ambiente virtual ativo (`.venv\Scripts\Activate.ps1` no Windows, `source .venv/bin/activate` no Linux):

```bash
pytest
```

O teste com os modelos faciais reais roda quando os `.onnx` estão em `modelos/` e a variável `FACE_IMAGEM_TESTE` aponta para uma foto com um rosto:

```bash
FACE_IMAGEM_TESTE=/caminho/foto.jpg pytest tests/test_face.py
```

No PowerShell:

```powershell
$env:FACE_IMAGEM_TESTE = "C:\caminho\foto.jpg"; pytest tests\test_face.py
```

## Mutirão de teste

Para ver as telas com dados, crie um mutirão fictício deste ano, em andamento (de ontem a amanhã):

```bash
python manage.py criar_mutirao_teste
```

O comando cria:
- os postos de Serviços, Alimentação e Roupas, as instituições e os tipos de serviço;
- 48 pessoas, com credenciamentos, passagens, refeições, roupas e atendimentos de ontem e de hoje até agora;
- duas conferências esperando o operador e um café quase no fim, para o painel avisar;
- um usuário da equipe por perfil (`coordenacao.teste`, `credenciador.teste`, `operador.teste` e `operadora.teste`), com a senha mostrada no fim.

Use `--pessoas`, `--senha` e `--nome` para mudar o padrão.

Tudo é inventado. As "fotos" são desenhos com as iniciais e os modelos faciais são aleatórios, então uma foto real nunca confirma uma pessoa de teste: para testar o rosto, credencie você mesmo com foto. Os registros de teste não podem ser apagados, porque a auditoria é imutável. Para começar do zero no desenvolvimento, apague o `db.sqlite3` e rode `migrate` de novo.

## Áreas de acesso

A página inicial (`/`) reúne os atalhos de cada perfil: Coordenação, Credenciamento, Serviços, Alimentos, Roupas e Relatório e auditoria. Quem ainda não entrou vê todas as áreas e faz login ao abrir uma delas. Depois do login, cada pessoa vê só os atalhos que as permissões dela liberam; o mesmo quadro aparece no início do painel. Os atalhos ficam em `portal/acessos.py`.

Os três perfis já vêm com as permissões certas (migração `portal/0001_permissoes_dos_perfis`):

| Perfil | Pode |
|---|---|
| Coordenação | Painel em tempo real, relatório, encerrar o mutirão, cadastrar mutirões, postos, cotas, instituições e serviços, ver a auditoria e os envios para a nuvem, e também usar os postos |
| Credenciador | Credenciar pessoas e imprimir credenciais |
| Operador de posto | Identificar a pessoa, decidir a conferência e registrar refeições, roupas, atendimentos, refeições recebidas e doações |

Para cadastrar alguém da equipe, o administrador (superusuário) abre **Usuários** no painel, cria o usuário e o coloca em um perfil, em **Grupos**. Ao salvar, o usuário é marcado como **membro da equipe** e já pode entrar. Para tirar alguém, desmarque **Ativo**. Contas e perfis ficam só com o administrador, porque quem pode alterar usuários consegue se dar qualquer permissão.

## Telas do mutirão

Todas as telas são feitas para o celular e funcionam também no computador.

- **Credenciamento** (`/credenciamento/novo/`): nome (o único dado obrigatório), nome social, nascimento e documento se a pessoa tiver, prioridade, consentimento da foto e triagem dos serviços. Se a pessoa aceita, o credenciador tira a foto do rosto. Antes de gravar, o sistema procura um rosto parecido no mesmo mutirão para não criar duas credenciais da mesma pessoa. Depois abre a ficha com a credencial.
- **Credencial com QR** (RF-06): tamanho de cartão de crédito, com número, nome (o social, se houver), prioridade e um QR que leva só um código aleatório, nunca dados pessoais. Imprima uma de cada vez pela ficha ou em lote, por faixa de números, em `/credenciamento/credenciais/`: são 8 por folha A4, com linha pontilhada para recortar.
- **Postos** (`/posto/`): o operador escolhe o posto uma vez e deixa a tela aberta. Para cada pessoa:
  - **Rosto**: tira a foto. Acima do limiar, libera. Abaixo, mostra a pessoa mais parecida para o operador conferir com a foto de referência (RD-04).
  - **QR**: fotografa o QR da credencial e libera.
  - **Número da credencial**: sempre passa pela conferência, porque qualquer um pode dizer um número.

  Liberada a pessoa, a tela mostra o que vale para o setor:
  - **Alimentos**: café e almoço dentro da cota do dia. A segunda retirada é bloqueada e mostra a hora da primeira.
  - **Roupas**: peças do estoque doado dentro da cota da pessoa.
  - **Serviços**: atendimento por instituição e tipo de serviço, com os serviços que ela pediu na triagem.
- **Coordenação** (`/mutirao/`):
  - **Painel em tempo real** (RF-15): pessoas credenciadas, passagens, atendimentos, refeições, roupas, conferências pendentes, estoque e últimas passagens, por dia. Atualiza sozinho a cada 15 segundos e pausa depois de 14 minutos sem uso, para a sessão de 15 minutos continuar valendo.
  - **Relatório final** (RF-16): público, acesso aos setores, serviços, alimentação, roupas e proteção dos dados, com planilha CSV e versão para imprimir ou salvar em PDF.
  - **Encerrar o mutirão** (RF-18): para o credenciamento e os postos e apaga de vez as fotos e os modelos faciais. Os números continuam para o relatório e a auditoria.

A câmera abre pelo próprio campo de foto da página (o app de câmera do celular), sem pedir permissão ao navegador, então funciona em HTTP e em HTTPS. O celular reduz a foto para até 1280 px antes de enviar; o servidor guarda a referência com no máximo 640 px, em JPEG e sem metadados. Sem os modelos `.onnx`, o posto avisa e segue pelo QR e pelo número.

## Servidor do mutirão sem internet

O sistema não depende de internet: não usa CDN, fontes externas nem serviços de fora, e o reconhecimento facial roda no próprio servidor. No mutirão, um computador na rede Wi-Fi do evento faz o papel de servidor e os celulares da equipe abrem o endereço dele.

1. Ligue o computador e os celulares no mesmo roteador e descubra o IP do computador (`hostname -I` no Linux ou `ipconfig` no Windows, por exemplo `192.168.0.10`).
2. No `.env` do computador, inclua o IP: `DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.0.10`.
3. Suba o servidor com `python manage.py runserver 0.0.0.0:8000` e abra `http://192.168.0.10:8000` nos celulares. No Windows, se o Firewall perguntar, permita o acesso do Python.

Assim é para ensaio, em modo de desenvolvimento (`DJANGO_DEBUG=1`). No mutirão de verdade, com `DJANGO_DEBUG=0`, os dados precisam passar por HTTPS (RNF-08). Coloque um proxy HTTPS na frente do Django, por exemplo o [Caddy](https://caddyserver.com) com certificado interno, e ligue `DJANGO_PROXY_HTTPS=1` no `.env`. Exemplo de `Caddyfile`:

```
https://192.168.0.10 {
    tls internal
    handle_path /static/* {
        root * /caminho/do/popruajud/staticfiles
        file_server
    }
    reverse_proxy 127.0.0.1:8000
}
```

Rode `python manage.py collectstatic` uma vez e deixe o Django escutando só em `127.0.0.1:8000`. O certificado interno não é reconhecido pelos celulares: aceite o aviso uma vez em cada aparelho ou instale neles a autoridade raiz do Caddy.

## Sincronização com a nuvem

Quando a internet volta, o servidor do mutirão envia para a nuvem o que registrou (RNF-04). A nuvem é outra instalação do PopRuaJud, que reúne os mutirões.

- **Na nuvem**, no `.env`, um par `origem:token` para cada servidor de mutirão: `SINCRONIZACAO_ORIGENS=mutirao-se:TOKEN_1,mutirao-lapa:TOKEN_2`. Gere cada token com `python -c "import secrets;print(secrets.token_urlsafe(32))"`. Não troque o nome da origem depois do primeiro envio.
- **No servidor do mutirão**, no `.env`: `SINCRONIZACAO_DESTINO=https://endereco-da-nuvem/sincronizacao/receber/` e `SINCRONIZACAO_TOKEN=TOKEN_1`.

```bash
python manage.py sincronizar             # envia uma vez
python manage.py sincronizar --a-cada 300  # tenta de 5 em 5 minutos até Ctrl+C
python manage.py sincronizar --tudo      # reenvia tudo (por exemplo, se a nuvem foi reinstalada)
```

Cada envio leva só os registros novos ou alterados desde o último envio confirmado. Se a conexão cair no meio, o próximo continua de onde parou, e reenviar não duplica nada na nuvem. Vão mutirões, postos, pessoas, passagens, atendimentos, entregas, recebimentos, doações e a auditoria. Usuários vão só com o nome de usuário e o nome; na nuvem viram contas inativas, sem senha. **Fotos e modelos faciais nunca saem do servidor do mutirão.** Exclusões não são enviadas. O histórico fica no painel, em **Envios para a nuvem**.

## Onde está cada requisito

| Pasta | Setor | Requisitos |
|---|---|---|
| `mutirao/` | Gestão do mutirão: evento, postos, cotas, perfis, painel, relatório e encerramento | RF-01, RF-02, RF-15, RF-16, RF-18 |
| `credenciamento/` | Credenciamento: dados mínimos, consentimento, foto, credencial com QR, triagem | RF-03 a RF-07, RD-01, RD-02, RD-05, RD-06, RNF-10 |
| `acesso/` | Reconhecimento facial, telas dos postos, conferência, atendimentos | RF-08, RF-09, RF-14, RD-03, RD-04, RNF-09 |
| `entregas/` | Alimentos e roupas: cotas, bloqueio da 2ª retirada, estoque | RF-10 a RF-13 |
| `auditoria/` | Trilha de auditoria somente de inclusão | RF-17, RNF-12 |
| `sincronizacao/` | Envio do servidor do mutirão para a nuvem | RNF-04 |
| `portal/` | Áreas de acesso por perfil, permissões dos perfis, tema e telas do celular | RF-01 |
| `core/cripto.py` | Fotos e modelos faciais cifrados em AES-256 | RNF-08 |
| `config/settings.py` | Senhas com bcrypt, sessão de 15 min, HTTPS | RNF-08 |

## Situação

Todas as etapas do cronograma (item 3.b) estão prontas:

- credenciamento com consentimento, foto e triagem;
- credencial com QR para impressão;
- telas dos postos com rosto, QR e número;
- entregas com cotas;
- painel em tempo real e relatório final;
- eliminação dos dados faciais ao encerrar;
- operação sem internet com sincronização;
- permissões dos perfis.

O formato oficial do relatório do CNJ não está nos documentos do projeto. O relatório final traz os números consolidados e a planilha CSV, que serve para preencher o formulário oficial quando ele for definido.

## Privacidade

Fotos, modelos faciais, o arquivo `.env` e os modelos `.onnx` nunca entram no repositório. O reconhecimento facial só compara o rosto com pessoas credenciadas que consentiram (RD-02, RD-03) e, abaixo do limiar, o operador decide (RD-04). Quem recusa a foto entra pelo QR da credencial. As fotos e os modelos faciais são apagados ao encerrar o mutirão e nunca vão para a nuvem.

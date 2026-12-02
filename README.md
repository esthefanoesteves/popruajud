# PopRuaJud · Controle de Acesso

Credenciamento com reconhecimento facial pelo celular para liberar o acesso aos setores e controlar as entregas de alimentos e roupas nos mutirões Pop Rua Jud do TRF3 e da PRR3.

Trabalho de Laboratório de Engenharia de Software (IES301), FATEC-SP, 2026.2. Autor: Esthefano Guimarães Esteves.

## O que o sistema faz

| Quem | Onde | O que faz |
|---|---|---|
| Credenciador | Celular do posto de Credenciamento | Lê o termo, tira a foto (com checagem de quem já é credenciado), registra os dados mínimos e a triagem e entrega a credencial QR a quem não quer foto |
| Operador de posto | Celular dos postos de Serviços, Alimentos e Roupas | Identifica a pessoa pelo rosto ou pela credencial QR e registra atendimentos, refeições e roupas, com cota e bloqueio da 2ª retirada; registra recebimentos de refeições e doações de roupas |
| Coordenação | Painel administrativo (computador) | Cadastra mutirão, postos, cotas, serviços, instituições e operadores; acompanha o painel em tempo real; gera o relatório final com os 15 indicadores do CNJ; consulta a auditoria; encerra o mutirão |

A pessoa atendida não precisa de celular nem de documento: só o nome é obrigatório. Quem não quer foto usa a credencial QR e tem os mesmos atendimentos. O algoritmo nunca nega atendimento sozinho: quando o rosto não é confirmado, o operador vê a foto de referência e decide.

## Arquitetura

```mermaid
flowchart LR
    subgraph evento["Local do mutirão (sem depender de internet)"]
        cel["Celulares dos postos<br/>navegador, sem aplicativo"]
        wifi(("Wi-Fi do evento"))
        subgraph servidor["Servidor local (notebook ou mini PC)"]
            https["Caddy<br/>HTTPS da rede local"]
            app["Django + Gunicorn<br/>telas dos postos e painel"]
            db[("PostgreSQL")]
            face["OpenCV<br/>YuNet + SFace"]
            copias["Cópia cifrada<br/>de hora em hora"]
        end
        cel --- wifi --- https --> app
        app --- db
        app --- face
        db -.-> copias
    end
    app -- "retrato com números agregados<br/>a cada 5 min, quando há internet" --> nuvem["Nuvem<br/>mesma aplicação, MODO_NUVEM=1<br/>painel e relatório, só leitura"]
```

- Um sistema Django organizado por setor. Duas interfaces sobre o mesmo servidor: as telas do celular para os postos (RNF-05) e o painel administrativo para a coordenação.
- O reconhecimento facial roda no servidor, em módulo isolado (`acesso/face.py`). O celular só captura a imagem; o QR da credencial também é lido no servidor, com o OpenCV.
- Só o servidor local grava dados. A nuvem recebe apenas números agregados (painel, 15 indicadores do CNJ, estoque); nome, credencial, foto e modelo facial nunca saem do servidor local (RNF-04).
- Nenhuma página usa CDN ou recurso externo: tudo é servido pelo próprio servidor e funciona com a internet desligada.

## Stack

- Python 3.12+ com Django 5.2 LTS
- PostgreSQL (SQLite no desenvolvimento rápido)
- OpenCV: YuNet detecta o rosto e SFace gera o modelo facial; `QRCodeDetector` lê o QR. Modelos abertos (MIT e Apache 2.0), sem custo de licença.
- segno (QR em SVG), cryptography (AES-256-GCM), WhiteNoise, Gunicorn
- Docker Compose para o servidor do evento, com Caddy para o HTTPS da rede local

## Estrutura do código

| Pasta | Setor | O que tem | Requisitos |
|---|---|---|---|
| `core/` | Base | Layout e CSS das telas do celular, câmera (`camera.js`), criptografia, cópia de segurança | RNF-03, RNF-05 a RNF-08 |
| `mutirao/` | Gestão do mutirão | Mutirão, postos, cotas, perfis, escolha do posto, operadores, encerramento, dados de demonstração | RF-01, RF-02, UC-02, UC-03, UC-18 |
| `credenciamento/` | Credenciamento | Termo, foto e checagem de parecidos, dados mínimos, triagem, credencial QR | RF-03 a RF-07, RD-01, RD-02, RD-05, RD-06, RNF-10 |
| `acesso/` | Reconhecimento e acesso | Reconhecimento facial, leitura do QR, conferência do operador, Serviços; catálogo de serviços e instituições | RF-08, RF-09, RF-14, RF-19, RD-03, RD-04, RNF-09 |
| `entregas/` | Alimentos e Roupas | Cotas, bloqueio da 2ª retirada, estoque, recebimentos e doações | RF-10 a RF-13 |
| `painel/` | Gestão | Painel em tempo real, relatório do CNJ, retratos para a nuvem | RF-15, RF-16, RD-07, RNF-04 |
| `auditoria/` | Auditoria | Trilha somente de inclusão | RF-17, RNF-12 |
| `config/` | Configuração | Settings (bcrypt, sessão de 15 min, HTTPS), endereços locais e da nuvem | RNF-08 |
| `tests/` e `e2e/` | Testes | 126 testes automáticos (pytest) e o teste de ponta a ponta no navegador (`e2e/LEIA-ME.md`) | 3.i |

As regras de negócio ficam nos módulos `regras.py` de cada app; as telas (`views.py`) só validam a entrada e chamam as regras. Toda gravação registra na auditoria.

## Como rodar no Windows (desenvolvimento)

```powershell
git clone https://github.com/esthefanoesteves/popruajud.git
cd popruajud
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env          # e preencha CHAVE_DADOS_FACIAIS (o .env.example mostra como gerar)
python scripts\baixar_modelos.py
python manage.py migrate
python manage.py createsuperuser
python manage.py dados_demo --senha <senha-dos-operadores> --movimento 40
python manage.py runserver
```

- Telas dos postos: http://localhost:8000 (entre como `credenciador` ou `operador`, com a senha do `dados_demo`).
- Painel administrativo: http://localhost:8000/admin (entre como `coordenacao` ou com o superusuário).

O `dados_demo` cria um mutirão de ontem até daqui a 4 dias, com seis postos, as instituições e os 15 serviços do CNJ oferecidos, estoque de refeições e roupas e três operadores (`credenciador`, `operador` e `coordenacao`). Com `--movimento`, cria pessoas fictícias e um dia inteiro de atendimentos e entregas ontem, para o painel e o relatório terem números. Pode rodar de novo: o que já existe é aproveitado, e operador que já existia mantém a senha (use `--redefinir-senhas` para trocar).

No PowerShell, `python` sem a venv ativa é o Python do Windows, que não tem Django. Use `.venv\Scripts\python.exe manage.py ...` ou ative a venv antes.

### Câmera no navegador

A câmera ao vivo só abre em HTTPS ou em `localhost`. No computador, `localhost` funciona direto. No celular pela rede local, por HTTP, as telas oferecem o botão **Abrir câmera do celular**, que usa a câmera nativa, e o fluxo inteiro funciona do mesmo jeito. No evento, o HTTPS vem do Caddy (seção seguinte).

## Testes

```powershell
pytest
```

Os testes usam um reconhecedor facial falso, que gera vetores a partir dos bytes da imagem, para testar todas as regras sem os modelos `.onnx`. O teste com os modelos reais roda quando os `.onnx` estão em `modelos/` e `FACE_IMAGEM_TESTE` aponta para uma foto com um rosto:

```powershell
$env:FACE_IMAGEM_TESTE="C:\caminho\foto.jpg"; pytest tests\test_face.py
```

O ciclo completo também foi testado no Chrome com câmera simulada e os modelos reais (credenciar com e sem foto, duplicidade, Serviços, Alimentos com bloqueio, Roupas, conferência do operador, credencial QR, painel e relatório). O roteiro e o resultado estão na documentação de testes e homologação (itens 3.i e 3.l).

## Implantação no evento

O servidor local fica no local do mutirão, ligado a um roteador Wi-Fi próprio. Os celulares dos postos falam só com ele.

1. **Equipamento:** um notebook ou mini PC com Docker, um segundo disco (pendrive ou HD externo) para as cópias, um roteador Wi-Fi e os celulares dos postos com Chrome ou Safari.
2. **Rede:** reserve no roteador um IP fixo para o servidor (ex.: `192.168.0.10`).
3. **Configuração:** copie `.env.example` para `.env` e preencha a seção do servidor do evento: `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY`, `CHAVE_DADOS_FACIAIS`, `POSTGRES_PASSWORD`, `ENDERECO_LOCAL`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` e `PASTA_COPIAS`. Guarde a `CHAVE_DADOS_FACIAIS` fora do servidor: sem ela, fotos e cópias não abrem.
4. **Subir** (com internet, antes do evento, para baixar as imagens e os modelos faciais):
   ```bash
   docker compose -f docker-compose.evento.yml up -d --build
   docker compose -f docker-compose.evento.yml exec web python manage.py createsuperuser
   ```
   Confira com `docker compose -f docker-compose.evento.yml ps`: `db` e `web` aparecem como *healthy*. O `web` roda as migrações ao subir, e `retratos` e `copias` só começam depois dele.
5. **Certificado nos celulares:** o Caddy cria uma autoridade certificadora própria para o HTTPS da rede local. Copie o certificado raiz e instale uma vez em cada celular dos postos:
   ```bash
   docker compose -f docker-compose.evento.yml cp https:/data/caddy/pki/authorities/local/root.crt ./certificado-popruajud.crt
   ```
   - Android: Configurações › Segurança › Criptografia e credenciais › Instalar certificado › Certificado CA.
   - iPhone: abra o arquivo, instale o perfil em Ajustes e ative em Ajustes › Geral › Sobre › Ajustes de Confiança de Certificados.
6. **Cadastro:** no painel administrativo, `https://<ENDERECO_LOCAL>/admin`, cadastre o mutirão, os postos, as cotas, os serviços oferecidos e os operadores.
7. **No evento:** cada operador abre `https://<ENDERECO_LOCAL>` no celular, entra e escolhe o posto.
8. **Fim:** gere o relatório final do CNJ e encerre o mutirão na tela dele (botão **Encerrar mutirão**).

O mesmo `docker-compose.evento.yml` sobe três serviços auxiliares com a mesma imagem: `retratos` (envio à nuvem a cada 5 minutos), `copias` (cópia cifrada de hora em hora na `PASTA_COPIAS`) e `https` (Caddy). O `copias` faz a primeira cópia ao subir e não copia banco sem nenhum mutirão cadastrado.

Se o banco se perder: suba de novo (o `web` cria um banco novo e migrado) e restaure a cópia mais recente da `PASTA_COPIAS`, que o `web` enxerga em `/copias`. O nome do arquivo traz a data e a hora.

```bash
docker compose -f docker-compose.evento.yml exec web python manage.py restaurar_copia /copias/<arquivo>.json.gz.aes
```

### Nuvem (opcional)

Na nuvem roda a mesma aplicação com `MODO_NUVEM=1`: ela só recebe os retratos em `/nuvem/retratos/` e mostra painel e relatório, sem edição e sem as telas dos postos. No servidor local, defina `NUVEM_URL=https://<nuvem>/nuvem/retratos/`, `NUVEM_CHAVE` (a mesma nos dois lados) e `NUVEM_ORIGEM`. Sem internet, o envio tenta de novo no ciclo seguinte; como cada retrato é completo, vale sempre o mais recente. A coordenação pode forçar o envio pelo botão **Enviar agora** no painel.

## Configuração (.env)

| Variável | Para quê | Padrão |
|---|---|---|
| `DJANGO_DEBUG` | `1` no desenvolvimento, `0` no evento | `0` |
| `DJANGO_SECRET_KEY` | Chave do Django (obrigatória com `DEBUG=0`) | só no desenvolvimento |
| `DJANGO_ALLOWED_HOSTS` | Endereços aceitos | `localhost,127.0.0.1` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Origens HTTPS aceitas (ex.: `https://192.168.0.10`) | vazio |
| `DATABASE_URL` | Banco; sem ela, SQLite | SQLite |
| `CHAVE_DADOS_FACIAIS` | AES-256 das fotos, modelos faciais e cópias (32 bytes em base64) | só no desenvolvimento |
| `FACE_LIMIAR` | Similaridade mínima para confirmar o rosto (RNF-09) | `0.363` |
| `FACE_LIMIAR_CONFERENCIA` | Abaixo do limiar e acima deste, o operador confere a foto (RF-14) | `0.2` |
| `NUVEM_URL`, `NUVEM_CHAVE`, `NUVEM_ORIGEM`, `NUVEM_INTERVALO` | Envio dos retratos à nuvem | desligado; 300 s |
| `MODO_NUVEM` | `1` na instância da nuvem | `0` |
| `COPIA_SEGURANCA_PASTA`, `COPIA_SEGURANCA_MANTER` | Pasta e quantidade de cópias guardadas | `copias/`; 48 |

O `FACE_LIMIAR` deve ser calibrado na homologação antes de cada evento, com fotos tiradas nos celulares e na luz do local: a documentação de homologação registra as medições feitas.

## Comandos de operação

| Comando | O que faz |
|---|---|
| `python manage.py dados_demo --senha <s> [--movimento N]` | Mutirão de demonstração |
| `python manage.py enviar_retratos [--uma-vez]` | Envia os retratos à nuvem a cada 5 minutos |
| `python manage.py copia_seguranca [--a-cada 3600]` | Cópia de segurança cifrada |
| `python manage.py restaurar_copia <arquivo>` | Restaura uma cópia num banco vazio e migrado |
| `python manage.py changepassword <usuário>` | Troca a senha de um operador |

## Segurança e privacidade

- Senhas com bcrypt; sessão expira em 15 minutos sem uso; HTTPS fora do desenvolvimento (RNF-08).
- Fotos e modelos faciais cifrados em AES-256-GCM no banco; o painel administrativo não mostra a foto (RNF-08).
- O rosto só é comparado com pessoas credenciadas que consentiram, no mesmo mutirão (RD-02, RD-03). Abaixo do limiar, quem decide é o operador (RD-04).
- O QR da credencial leva só um código aleatório, sem dado pessoal (RF-06).
- Auditoria somente de inclusão: nem o operador nem o código alteram ou apagam registros (RNF-12).
- Os perfis veem só o que precisam: o credenciador só credencia; o operador só atende nos postos; a coordenação não consegue mexer em superusuário nem dar permissões avulsas.
- Fotos, modelos faciais, o arquivo `.env`, as cópias e os modelos `.onnx` nunca entram no repositório.

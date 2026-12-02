# Teste de ponta a ponta (e2e)

Roda o ciclo completo dos critérios de aceite no Chrome instalado na máquina, com a câmera falsa do Chrome alimentada por imagens, e os modelos faciais reais. Tira os prints das telas usados no item 3.g.

O que verifica (23 itens): login obrigatório; credenciar com e sem foto; checagem de duplicidade com "É a mesma pessoa"; credencial QR em crachá e pulseira; reconhecimento do rosto em Serviços; registro de atendimento; almoço entregue e segunda retirada bloqueada; roupa com baixa no estoque; doação e recebimento; conferência do operador para um rosto não confirmado; ciclo completo pela credencial QR; painel, dia anterior e relatório do CNJ; nenhum pedido para fora do servidor local.

## Preparar

1. Ambiente separado: `py -m venv .venv-e2e` e `.venv-e2e\Scripts\pip install -r requirements-e2e.txt`.
2. Três fotos de rosto de pessoas diferentes, `rosto1.jpg`, `rosto2.jpg` e `rosto3.jpg`. Para não usar foto de ninguém real, use rostos sintéticos (por exemplo, de thispersondoesnotexist.com). Fotos não entram no repositório.
3. Gere os vídeos da câmera falsa numa pasta `cameras/`:
   ```powershell
   .venv-e2e\Scripts\python e2e\camera_falsa.py rosto1.jpg cameras\rosto1.y4m 420
   .venv-e2e\Scripts\python e2e\camera_falsa.py rosto1.jpg cameras\rosto1-menor.y4m 300
   .venv-e2e\Scripts\python e2e\camera_falsa.py rosto2.jpg cameras\rosto2.y4m 420
   .venv-e2e\Scripts\python e2e\camera_falsa.py rosto3.jpg cameras\rosto3.y4m 420
   ```
4. Banco separado com os dados de demonstração e o servidor:
   ```powershell
   $env:DATABASE_URL="sqlite:///e2e.sqlite3"
   .venv\Scripts\python manage.py migrate
   .venv\Scripts\python manage.py dados_demo --senha Demo-PopRua-2026
   .venv\Scripts\python manage.py runserver 127.0.0.1:8765 --noreload
   ```

## Rodar

Em outro terminal, com o mesmo `DATABASE_URL`:

```powershell
.venv-e2e\Scripts\python e2e\e2e.py http://127.0.0.1:8765 Demo-PopRua-2026 cameras prints ".venv\Scripts\python.exe|manage.py"
```

O último argumento é opcional: com ele, o teste cria um dia de movimento fictício antes dos prints do painel. O resultado fica em `prints/resultado.json` e o código de saída é 0 quando tudo passa.

## Contra o servidor do evento (Docker)

Com o `docker-compose.evento.yml` no ar e os dados de demonstração carregados (`docker compose -f docker-compose.evento.yml exec web python manage.py dados_demo --senha Demo-PopRua-2026`), use o endereço HTTPS do servidor. O teste aceita o certificado próprio do Caddy.

```powershell
.venv-e2e\Scripts\python e2e\e2e.py https://192.168.0.10 Demo-PopRua-2026 cameras prints "docker|compose|-f|docker-compose.evento.yml|exec|-T|web|python|manage.py"
```

Antivírus que inspeciona HTTPS (como o Kaspersky) pode trocar a página por um aviso de certificado. Nesse caso, publique o Caddy noutra porta só para o teste (por exemplo, `9443:443`) e use `https://<IP>:9443`.

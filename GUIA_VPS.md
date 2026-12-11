# Robô na VPS Linux (Docker)

Esta branch (`feat/linux-vps-portability`) roda o robô num contêiner Linux. O Windows continua funcionando como antes (`setup.ps1`, `mega-rpa.ps1`).

O contêiner reúne: Chromium visível sob uma tela virtual (Xvfb, página fixa em 1360x768), noVNC para o CAPTCHA e o painel web (`:8765`).

## 1. Requisitos da VPS

- Ubuntu 24.04 LTS, 2 vCPU, 4 GB de RAM (8 GB se sobrar), 20 GB de disco. De preferência em São Paulo, por causa da latência do canvas do Mega.
- Docker Engine com o plugin Compose.
- Disco criptografado, se o provedor oferecer: o volume guarda notas, boletos, o perfil do navegador e o ledger.

## 2. Primeira subida

```bash
git clone <repositório> markinvest-auto && cd markinvest-auto
git switch feat/linux-vps-portability
cp .env.example .env      # preencha os 4 logins
docker compose up -d --build
docker compose exec robo python -m mega_rpa doctor
```

O painel fica em `http://127.0.0.1:8765` **da própria VPS**: a porta só é publicada em loopback. Para ver do seu computador sem expor nada:

```bash
ssh -L 8765:127.0.0.1:8765 usuario@ip-da-vps     # e abra http://localhost:8765
```

Dados e configuração ficam no volume `robo-data` (`/data`): `config.local.json`, `.local/` (ledger, sessões, coordenadas), `profile/` (login do navegador) e `downloads/`.

## 3. Acesso pela internet (opcional, quando houver domínio)

Nunca publique a porta 8765 direto. Duas opções, escolhidas no `.env`:

**A. Usuário e senha no próprio painel** (`basic`). Use só atrás de HTTPS (túnel ou proxy com TLS):

```
MEGA_RPA_AUTH=basic
MEGA_RPA_AUTH_USER=nome
MEGA_RPA_AUTH_PASSWORD=<12 caracteres ou mais>
MEGA_RPA_ALLOWED_HOSTS=robo.seudominio.com.br
```

**B. Cloudflare Tunnel + Access** (login por e-mail, sem porta aberta):

```
MEGA_RPA_AUTH=cloudflare
MEGA_RPA_CF_TEAM_DOMAIN=suaequipe.cloudflareaccess.com
MEGA_RPA_CF_AUD=<Application Audience (AUD) tag do app no Access>
MEGA_RPA_ALLOWED_HOSTS=robo.seudominio.com.br
TUNNEL_TOKEN=<token do túnel>
```

e `docker compose --profile tunnel up -d`. No painel da Cloudflare o serviço do túnel aponta para `http://robo:8765`.

Se `MEGA_RPA_AUTH` estiver preenchido de forma incompleta, o painel **não sobe** (nunca cai para acesso aberto). `/healthz` é a única rota sem login.

## 4. CAPTCHA

No painel, **Nova execução → Conectar sessão**. Quando o portal pedir o CAPTCHA, a tela **Ao vivo** abre a aba **Tela remota** (noVNC): resolva ali. O login fica mantido na sessão, como no Windows.

IPs de datacenter costumam receber mais desafios. Se ficar insuportável, peça à Senior um usuário de integração ou liberação do IP da VPS.

## 5. Operação

| Tarefa | Comando |
|---|---|
| Logs | `docker compose logs -f robo` |
| Atualizar | `git pull && docker compose up -d --build` |
| Doctor | `docker compose exec robo python -m mega_rpa doctor` |
| Rodar um comando | `docker compose exec robo python -m mega_rpa follow-up --limite 1` |
| Backup do ledger | `docker compose exec robo python -c "import sqlite3;s=sqlite3.connect('/data/.local/mega_rpa.sqlite3');d=sqlite3.connect('/data/.local/backup.sqlite3');s.backup(d)"` e copie `backup.sqlite3` |
| Backup completo | `docker run --rm -v markinvest-auto_robo-data:/data -v "$PWD":/out alpine tar czf /out/robo-data.tgz /data` |

Agende o backup do ledger (cron do host). O arquivo `robo-data.tgz` contém dados reais e o login do navegador: guarde criptografado.

## 6. Diferenças em relação ao Windows

- OCR: só o RapidOCR (o OCR do Windows não existe no Linux). Em 11 capturas reais ele leu os mesmos 130 rótulos e 208 valores que o modo preciso do Windows, em cerca de 5 s por tela.
- A janela do navegador não é maximizada: a página é fixada em `MEGA_RPA_VIEWPORT=1360x768`, o tamanho calibrado em `layout.py`. Não mude sem recalibrar.
- O painel escuta em `0.0.0.0` dentro do contêiner, mas só aceita hosts de `MEGA_RPA_ALLOWED_HOSTS` (mais localhost).
- `lancar` continua com `writes_enabled=false` no modelo `config.docker.json`: revise antes de liberar gravação.

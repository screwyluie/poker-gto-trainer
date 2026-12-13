# Deploying to the home server

Result: `https://poker.bluemedia.services`, behind an Nginx Proxy Manager
login with one user per friend. The container has no published ports. NPM
reaches it over NPM's Docker network, so the proxy login can't be bypassed.

On the server:

| path | what |
|---|---|
| `~/projects/poker-gto-trainer/` | the project: code, Dockerfile, `deploy/docker-compose.yml` |
| `~/projects/TexasSolver/` | TexasSolver source (console branch); the image compiles it |
| `/vault-cache/container-stuff/poker-trainer/data/` | saved tables (the app writes here) |
| `/vault-cache/container-stuff/poker-trainer/solver_postflop/` | your pre-solved flops, mounted read-only |

## 1. Copy the project and solved flops to the server (from WSL)

Check out `solver-hints` with everything committed, then:

```bash
cd ~/poker-gto-trainer
git checkout solver-hints
SERVER=you@your-server            # however you ssh to the home server
VAULT=/vault-cache/container-stuff/poker-trainer

rsync -a --delete --exclude data/solver_postflop --exclude data/web \
      ./ $SERVER:projects/poker-gto-trainer/
rsync -a --delete --exclude build --exclude install ~/TexasSolver/ $SERVER:projects/TexasSolver/
ssh $SERVER "mkdir -p $VAULT/data $VAULT/solver_postflop && sudo chown -R 1000:1000 $VAULT/data"
rsync -a --info=progress2 data/solver_postflop/ $SERVER:$VAULT/solver_postflop/
```

Later updates: re-run the first `rsync` line, then step 3 with `--build`.
The flops only need copying again when you solve new spots.

## 2. Fill in the compose file (on the server)

Edit `~/projects/poker-gto-trainer/deploy/docker-compose.yml`:

1. `SESSION_KEY`: paste the output of `openssl rand -hex 32`.
2. `SOURCE_URL`: your public repo with this code.
3. Network `name`: NPM's network, from
   `docker inspect <npm-container> --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'`

## 3. Build and start

```bash
cd ~/projects/poker-gto-trainer/deploy
docker compose up -d --build
docker exec <npm-container> curl -s http://poker-trainer:8000/healthz    # {"ok":true}
```

The first build compiles TexasSolver and takes a few minutes. Rebuilds reuse that layer.
In Dockhand you can add the same compose file as a stack, but build from the
command line, since the build needs the project folder next to it.

## 4. DNS

- **External DNS:** point `poker.bluemedia.services` at your home IP, the same way
  as your other hosts (an A record, or a CNAME to an existing name).
- **Pi-hole:** add a Local DNS record `poker.bluemedia.services` with your server's
  LAN IP, so it stays on the LAN at home.
- **SonicWall:** 80/443 must already forward to the home NPM if it serves other
  public sites. If not, forward TCP 80 and 443 to the server.

## 5. Nginx Proxy Manager

**Access list** (Access Lists, then Add):
- Details: name `Poker friends`, **Satisfy Any off**, **Pass Auth to Host on**.
  The app reads the friend's user name from the login, so Pass Auth to Host must be on.
- Authorization: one user per friend (user name = name shown at the table).
- Access: `allow` `all`. The login is still required, because Satisfy Any is off.

**Proxy host** (Hosts, Proxy Hosts, then Add):
- Details: domain `poker.bluemedia.services`, scheme `http`, forward hostname
  `poker-trainer`, port `8000`, **Websockets Support on**, Block Common Exploits on,
  Access List `Poker friends`.
- SSL: request a Let's Encrypt certificate, Force SSL on, HTTP/2 on.
- Advanced: paste this. The game's live connection uses the session cookie set
  when the page loads, because some browsers (Safari) don't send proxy logins on
  WebSocket connections.

```nginx
location /ws {
    auth_basic off;
    set $poker_upstream http://poker-trainer:8000;
    proxy_pass $poker_upstream;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header Authorization "";
    proxy_read_timeout 1h;
}
```

## 6. Try it

Open `https://poker.bluemedia.services`, sign in, and press **New game**.

## Local testing (no proxy)

```bash
DEV=1 uvicorn web.server:app --port 8000
# http://localhost:8000/?user=you   <- ?user= is needed in DEV mode
```

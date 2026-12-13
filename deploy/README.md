# Deploying to the home server

Result: `https://poker.bluemedia.services`, behind an Nginx Proxy Manager
login with one user per friend. The container has no published ports. NPM
reaches it over NPM's Docker network, so the proxy login can't be bypassed.

Folder on the server: `/vault-cache/container-stuff/poker-trainer/`

| path | what |
|---|---|
| `src/` | the code (build context for the image) |
| `data/` | saved tables (the app writes here) |
| `solver_postflop/` | your pre-solved flops, mounted read-only |

## 1. Copy the code and solved flops to the server (from WSL)

Commit everything on `solver-hints` first: `git archive` only copies committed files.

```bash
cd ~/poker-gto-trainer
git checkout solver-hints
SERVER=you@your-server            # however you ssh to the home server
DEST=/vault-cache/container-stuff/poker-trainer

ssh $SERVER "mkdir -p $DEST/src $DEST/data $DEST/solver_postflop && rm -rf $DEST/src/*"
git archive solver-hints | ssh $SERVER "tar -x -C $DEST/src"
rsync -a --info=progress2 data/solver_postflop/ $SERVER:$DEST/solver_postflop/
```

Later updates: re-run the `ssh ... rm -rf` and `git archive` lines, then step 2.
The flops only need copying again when you solve new spots.

## 2. Build the image (on the server)

```bash
DEST=/vault-cache/container-stuff/poker-trainer
sudo chown -R 1000:1000 $DEST/data          # the app runs as uid 1000
cd $DEST/src && docker build -t poker-trainer:latest .
```

The first build compiles TexasSolver and takes a few minutes. Rebuilds reuse that layer.

## 3. Start the container (Dockhand)

1. Find NPM's network:
   `docker inspect <npm-container> --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'`
2. Make a session key: `openssl rand -hex 32`
3. Create a stack from `deploy/docker-compose.yml` and fill in the three
   `CHANGE-ME` values: `SESSION_KEY`, `SOURCE_URL` (your public repo with this
   code) and the network name. Deploy.
4. Check NPM can reach it:
   `docker exec <npm-container> curl -s http://poker-trainer:8000/healthz` should print `{"ok":true}`.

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

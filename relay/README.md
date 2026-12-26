# JARVIS relay

Lets a phone reach its PC from any network, without opening a port and without a VPN app. The PC and
the phone both connect **out** to the relay, which passes sealed messages between them. It has no keys,
stores nothing, and needs no accounts. The same Worker serves the browser version of JARVIS and the small updates of the Android app.

What it can and cannot see: [docs/SECURITY.md](../docs/SECURITY.md#the-connection-between-phone-and-pc).

## Run your own on Cloudflare

The free plan is enough for you and your friends. Cloudflare limits it per day (100,000 requests; 20 messages
count as one) and the live picture of the PC uses most of it, so a relay for very many people needs the paid plan.
You need Node 22 and a Cloudflare account.

```bash
cd apps/mobile && npm ci && npm run build:web   # the browser version
cd ../../relay && npm ci
npx wrangler login
npm run deploy                                  # prints https://jarvis-relay.<you>.workers.dev
```

Then put the address in `%LOCALAPPDATA%\Jarvis\settings.env` on the PC, restart JARVIS and pair again:

```
JARVIS_RELAY_URL=https://jarvis-relay.<you>.workers.dev
```

## Or on any server

`jarvis-desktop relay --port 8780` is the same relay in Python. It needs a web server with HTTPS in
front of it, and it does not serve the browser version, so phones need the app.

## Work on it

`npm run dev` starts it at http://127.0.0.1:8790. The connection tests run against it:

```bash
cd apps/desktop
JARVIS_TEST_RELAY=http://127.0.0.1:8790 python -m pytest tests/test_link.py
```

# Sharing Project Sentinel on one public link

`share/gateway.py` puts both apps behind a **single origin** so one public URL
serves everything:

| Path              | Serves                          | Built from                |
| ----------------- | ------------------------------- | ------------------------- |
| `/`               | landing page                    | gateway                   |
| `/faultlab/`      | FaultLab UI                     | `faultlab-frontend/dist`  |
| `/sentinel/`      | Sentinel UI                     | `sentinel-frontend/dist`  |
| `/faultlab-api/*` | FaultLab API (proxy → `:8001`)  | —                         |
| `/sentinel-api/*` | Sentinel API (proxy → `:8002`)  | —                         |
| `/flab/*`         | alias of `/faultlab-api`        | —                         |
| `/sent/*`         | alias of `/sentinel-api`        | —                         |
| `/healthz`        | gateway + per-backend status    | —                         |

One tunnel, one public URL, but the two backends stay **separate services** —
independent processes, ports and databases. The short `/flab` and `/sent`
prefixes are what the bundled frontends call; `/faultlab-api` and
`/sentinel-api` are the self-describing public names (use these in docs/curl).

The frontends are built with relative API bases (`/flab`, `/sent`) so they work
on localhost, on a LAN IP and on the public tunnel without a rebuild.

Every edit under `share/` is snapshotted to `share/backups/<timestamp>/` before
being changed, so earlier versions are always recoverable.

## Build the frontends for the gateway

One command does both builds correctly:

```powershell
powershell -ExecutionPolicy Bypass -File .\share\build.ps1
```

**Always use this (or the commands below) instead of a plain `npm run build`.**
A plain build drops the `--base` flag and the `VITE_*_API_URL` env vars, which
produces a page whose assets 404 and whose API calls go to `localhost` — i.e.
the UI loads blank / shows OFFLINE over the public link.

<details>
<summary>Manual equivalent</summary>

```powershell
# FaultLab
cd faultlab-frontend
$env:VITE_FAULTLAB_API_URL='/flab'; $env:VITE_SENTINEL_UI_URL='/sentinel/'
npm.cmd run build -- --base=/faultlab/
cd ..

# Sentinel
cd sentinel-frontend
$env:VITE_SENTINEL_API_URL='/sent'; $env:VITE_FAULTLAB_UI_URL='/faultlab/'
npm.cmd run build -- --base=/sentinel/
cd ..
```

</details>

## Run everything

```powershell
# 1. backends
cd faultlab-backend;  python main.py     # :8001
cd sentinel-backend;  python main.py     # :8002

# 2. gateway (serves both UIs + proxies both APIs)
python share/gateway.py                  # :8080

# 3. public tunnel (no account needed)
cloudflared tunnel --url http://localhost:8080 --no-autoupdate
```

`cloudflared` prints a `https://<random>.trycloudflare.com` URL. Share that.

## Notes

- Quick tunnels are **temporary**: the URL dies when the `cloudflared` process
  stops, and a new URL is issued next time.
- Nothing is authenticated. Anyone with the link can trigger faults and approve
  recoveries on this machine. Stop the tunnel when you are done demoing.
- The local dev servers on `:5173` / `:5174` are unaffected by the gateway.
- Logs (when started through this workspace): `%TEMP%\sentinel-logs\`.
- Symptom: one app loads blank on the public link and the gateway log shows
  `GET /assets/... 404`. Cause: that frontend was rebuilt without the flags
  above. Fix: re-run `share\build.ps1` and hard-refresh the page.

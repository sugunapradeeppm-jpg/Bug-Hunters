"""
Single-origin gateway for Project Sentinel.

Serves both built frontends and proxies API traffic to the two FastAPI
backends so the whole demo can be shared behind ONE public URL.

Routes
------
/                 landing page with links to both apps + backend docs
/faultlab/*       FaultLab UI   (faultlab-frontend/dist)
/sentinel/*       Sentinel UI   (sentinel-frontend/dist)
/faultlab-api/*   FaultLab API  (http://127.0.0.1:8001)  <- separate backend
/sentinel-api/*   Sentinel API  (http://127.0.0.1:8002)  <- separate backend
/flab/*           alias of /faultlab-api (used by the built FaultLab UI)
/sent/*           alias of /sentinel-api (used by the built Sentinel UI)
/healthz          gateway + per-backend status

One tunnel, one URL, but each backend stays an independent process/port.

Run:  python share/gateway.py
"""

import os

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# One gateway process fans out to one independent backend per entry.
# `api_prefix` is the public, self-describing path; `ui_prefix` is only used
# by the bundled frontend build, so it stays short.
BACKENDS = {
    "faultlab": {
        "upstream": "http://127.0.0.1:8001",
        "api_prefix": "/faultlab-api",
        "alias_prefix": "/flab",
        "ui_prefix": "/faultlab",
        "health_path": "/health",
    },
    "sentinel": {
        "upstream": "http://127.0.0.1:8002",
        "api_prefix": "/sentinel-api",
        "alias_prefix": "/sent",
        "ui_prefix": "/sentinel",
        "health_path": "/api/dashboard",
    },
}

DIST = {
    cfg["ui_prefix"]: os.path.join(
        BASE_DIR, f"{name}-frontend", "dist"
    )
    for name, cfg in BACKENDS.items()
}

PORT = int(os.getenv("GATEWAY_PORT", "8080"))

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "content-encoding",
    "accept-encoding",
}

client = httpx.AsyncClient(timeout=60.0, follow_redirects=False)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

LANDING = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Project Sentinel — Autonomous Operations Suite</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 40px 20px;
    font-family: Inter, "Segoe UI", system-ui, sans-serif; color: #e6edf7;
    background: radial-gradient(1200px 600px at 20% -10%, #1b2b4a 0%, transparent 60%),
                radial-gradient(900px 500px at 110% 10%, #24133f 0%, transparent 55%),
                #080c14;
  }
  .wrap { width: min(980px, 100%); }
  .eyebrow { letter-spacing: .28em; font-size: 11px; text-transform: uppercase; color: #6f8ab0; }
  h1 { margin: 10px 0 6px; font-size: clamp(28px, 4vw, 44px); line-height: 1.1; }
  h1 span { background: linear-gradient(90deg, #4ea1ff, #b06cff); -webkit-background-clip: text; background-clip: text; color: transparent; }
  p.lede { color: #93a6bf; margin: 0 0 34px; max-width: 62ch; }
  .cards { display: grid; gap: 18px; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); }
  a.card {
    display: block; padding: 26px; border-radius: 18px; text-decoration: none; color: inherit;
    border: 1px solid #1e2c44; background: linear-gradient(180deg, #101a2b, #0b131f);
    transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease;
  }
  a.card:hover { transform: translateY(-3px); border-color: #3a6ea5; box-shadow: 0 18px 50px -20px #2f7bd8; }
  a.card.alt:hover { border-color: #8b5cf6; box-shadow: 0 18px 50px -20px #8b5cf6; }
  .tag { font-size: 10px; letter-spacing: .18em; text-transform: uppercase; color: #7aa2d6; }
  .card.alt .tag { color: #b18af7; }
  .card h2 { margin: 10px 0 8px; font-size: 22px; }
  .card p { margin: 0 0 18px; color: #8fa3bd; font-size: 14px; line-height: 1.55; }
  .go { font-size: 13px; font-weight: 600; color: #6fb3ff; }
  .card.alt .go { color: #c1a3ff; }
  footer { margin-top: 30px; font-size: 12px; color: #5c718c; }
  .apis { margin-top: 26px; display: flex; flex-wrap: wrap; align-items: center; gap: 14px; font-size: 12px; color: #6f8ab0; }
  .apis a { color: #6fb3ff; text-decoration: none; border: 1px solid #1e2c44; padding: 5px 10px; border-radius: 8px; background: #0d1624; }
  .apis a:hover { border-color: #3a6ea5; }
  code { font-family: "JetBrains Mono", Consolas, monospace; background: #0f1826; padding: 2px 6px; border-radius: 5px; border: 1px solid #1c2a40; }
</style>
</head>
<body>
  <main class="wrap">
    <div class="eyebrow">Bughunters · Public Demo</div>
    <h1>Project <span>Sentinel</span></h1>
    <p class="lede">An AI autonomous operations suite. FaultLab is the monitored target where you inject incidents;
      Sentinel watches it in real time, diagnoses anomalies and asks for human approval before recovering the service.</p>
    <div class="cards">
      <a class="card" href="/faultlab/">
        <div class="tag">Application A</div>
        <h2>FaultLab Console</h2>
        <p>Enterprise admin console for a deliberately unstable service. Trigger CPU, memory, latency and failure faults.</p>
        <div class="go">Open FaultLab →</div>
      </a>
      <a class="card alt" href="/sentinel/">
        <div class="tag">Application B</div>
        <h2>Project Sentinel</h2>
        <p>Autonomous monitoring, anomaly detection, AI investigation, approval-gated recovery and verification.</p>
        <div class="go">Open Sentinel →</div>
      </a>
    </div>
    <div class="apis">
      <span>Backends (separate services, same URL):</span>
      <a href="/faultlab-api/docs">FaultLab API</a>
      <a href="/sentinel-api/docs">Sentinel API</a>
      <a href="/healthz">Status</a>
    </div>
    <footer>Tip: trigger a fault in FaultLab, then watch Sentinel raise and resolve an incident.</footer>
  </main>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def landing():
    return LANDING


@app.get("/healthz")
async def healthz():
    out = {}
    for name, cfg in BACKENDS.items():
        entry = {
            "upstream": cfg["upstream"],
            "api_prefix": cfg["api_prefix"],
            "alias_prefix": cfg["alias_prefix"],
        }
        try:
            r = await client.get(cfg["upstream"] + cfg["health_path"])
            entry["status_code"] = r.status_code
        except Exception as exc:  # noqa: BLE001
            entry["error"] = str(exc)
        out[name] = entry
    return JSONResponse({"gateway": "ok", "backends": out})


@app.api_route("/flab/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_faultlab(request: Request, path: str):
    return await _proxy(request, BACKENDS["faultlab"]["upstream"], path, "/flab")


@app.api_route("/sent/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_sentinel(request: Request, path: str):
    return await _proxy(request, BACKENDS["sentinel"]["upstream"], path, "/sent")


async def _proxy(request: Request, upstream: str, path: str, prefix: str) -> Response:
    url = f"{upstream}/{path}"
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
    body = await request.body()
    try:
        upstream_res = await client.request(
            request.method,
            url,
            params=dict(request.query_params),
            headers=headers,
            content=body or None,
        )
    except httpx.HTTPError as exc:
        return JSONResponse(
            {"error": "upstream_unreachable", "upstream": upstream, "detail": str(exc)},
            status_code=502,
        )
    content = upstream_res.content
    ctype = upstream_res.headers.get("content-type", "")
    # Swagger UI hardcodes /openapi.json; point it back through this mount.
    if path.rstrip("/") == "docs" and "text/html" in ctype:
        text = content.decode("utf-8")
        text = text.replace("'/openapi.json'", f"'{prefix}/openapi.json'")
        text = text.replace(
            "'/docs/oauth2-redirect'", f"'{prefix}/docs/oauth2-redirect'"
        )
        content = text.encode("utf-8")
    resp_headers = {
        k: v for k, v in upstream_res.headers.items() if k.lower() not in HOP_BY_HOP
    }
    return Response(
        content=content,
        status_code=upstream_res.status_code,
        headers=resp_headers,
        media_type=ctype,
    )


def _make_proxy(prefix: str, upstream: str):
    async def handler(request: Request, path: str):
        return await _proxy(request, upstream, path, prefix)

    handler.__name__ = "proxy_" + prefix.strip("/").replace("-", "_")
    return handler


# Self-describing public API prefixes (/faultlab-api, /sentinel-api).
for _name, _cfg in BACKENDS.items():
    app.add_api_route(
        _cfg["api_prefix"] + "/{path:path}",
        _make_proxy(_cfg["api_prefix"], _cfg["upstream"]),
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )


def _index_response(prefix: str, directory: str) -> HTMLResponse:
    with open(os.path.join(directory, "index.html"), encoding="utf-8") as fh:
        html = fh.read()
    # Tolerate builds made with the default base ("/") by pointing root-absolute
    # asset URLs at this app's mount. A correct build (base=/faultlab/) is a no-op.
    html = html.replace('"/assets/', f'"{prefix}/assets/').replace(
        "'/assets/", f"'{prefix}/assets/"
    )
    return HTMLResponse(html)


FAVICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="14" fill="#0b131f"/>'
    '<path d="M32 12l16 6v12c0 11-7 18-16 22-9-4-16-11-16-22V18z" '
    'fill="none" stroke="#6fb3ff" stroke-width="4"/></svg>'
)


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(
        content=FAVICON,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


for prefix, directory in DIST.items():
    if not os.path.isdir(directory):
        raise RuntimeError(
            f"Missing build output for {prefix}: {directory}\n"
            "Run the frontend build first (see share/README-share.md)."
        )

    app.add_api_route(
        prefix,
        lambda p=prefix, d=directory: _index_response(p, d),
        methods=["GET"],
        include_in_schema=False,
    )
    app.add_api_route(
        prefix + "/",
        lambda p=prefix, d=directory: _index_response(p, d),
        methods=["GET"],
        include_in_schema=False,
    )
    app.mount(prefix, StaticFiles(directory=directory, html=True), name=prefix.strip("/"))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")

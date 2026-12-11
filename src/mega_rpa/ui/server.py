"""Local web panel: configuration, start/stop of the robot, live follow-up and history."""

from __future__ import annotations

import os
import threading
import webbrowser
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config import AppConfig, load_config
from ..errors import MegaRpaError
from . import remote, runs, settings_api
from .runner import Runner, RunnerError

DIST = Path(__file__).parent / "dist"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _env_set(name: str) -> set[str]:
    """Comma separated host names from an environment variable, lower-cased."""
    return {item.strip().lower() for item in os.environ.get(name, "").split(",") if item.strip()}


def create_app(root: Path | None = None, explicit_config: Path | None = None) -> FastAPI:
    root = (root or Path.cwd()).resolve()
    app = FastAPI(title="Mega RPA", docs_url=None, redoc_url=None, openapi_url=None)

    def config() -> AppConfig:
        path = explicit_config or (settings_api.config_path(root) if settings_api.config_path(root).is_file() else None)
        return load_config(path)

    runner = Runner(root, config().data_dir, explicit_config)
    app.state.runner = runner

    allowed_hosts = LOCAL_HOSTS | _env_set("MEGA_RPA_ALLOWED_HOSTS")
    allowed_origins = LOCAL_HOSTS | _env_set("MEGA_RPA_ALLOWED_ORIGINS") | _env_set("MEGA_RPA_ALLOWED_HOSTS")

    authenticator = remote.build_authenticator()

    def host_allowed(headers) -> bool:
        host = urlparse("//" + (headers.get("host") or "")).hostname or ""
        return not host or host.lower() in allowed_hosts

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        if authenticator is None or request.url.path == "/healthz" or authenticator.allows(request.headers):
            return await call_next(request)
        reply = JSONResponse({"erro": "Acesso não autorizado."}, status_code=401)
        if authenticator.challenge:
            reply.headers["WWW-Authenticate"] = f'Basic realm="{authenticator.realm}", charset="UTF-8"'
        return reply

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict:
        return {"ok": True}

    vnc_url = remote.register_vnc(
        app,
        host_allowed=host_allowed,
        origin_allowed=lambda name: name.lower() in allowed_origins,
        authenticator=authenticator,
    )

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = urlparse("//" + (request.headers.get("host") or "")).hostname or ""
        if host and host.lower() not in allowed_hosts:
            return JSONResponse({"erro": "Host não permitido."}, status_code=403)
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
            if (urlparse(origin).hostname or "").lower() not in allowed_origins:
                return JSONResponse({"erro": "Origem não permitida."}, status_code=403)
        return await call_next(request)

    @app.exception_handler(MegaRpaError)
    async def robot_error(_: Request, exc: MegaRpaError):
        return JSONResponse({"erro": str(exc)}, status_code=422)

    @app.exception_handler(RunnerError)
    async def runner_error(_: Request, exc: RunnerError):
        return JSONResponse({"erro": str(exc)}, status_code=409)

    @app.exception_handler(FileNotFoundError)
    async def missing(_: Request, exc: FileNotFoundError):
        return JSONResponse({"erro": str(exc)}, status_code=404)

    # -- overview ------------------------------------------------------
    @app.get("/api/estado")
    def state(console_after: int = 0) -> dict:
        cfg = config()
        return {
            "robo": runner.snapshot(console_after),
            "ambiente": cfg.environment,
            "hoje": date.today().isoformat(),
            "credenciais_faltando": settings_api.view(root)["credenciais_faltando"],
            "tela_remota": vnc_url,
        }

    @app.get("/api/semana")
    def week(offset: int = Query(0, ge=-52, le=52)) -> dict:
        first, last = runs.next_week(date.today(), offset)
        return {
            "inicio": first.isoformat(),
            "fim": last.isoformat(),
            "inicio_br": f"{first:%d/%m/%Y}",
            "fim_br": f"{last:%d/%m/%Y}",
            "offset": offset,
        }

    # -- robot control -------------------------------------------------
    @app.post("/api/execucoes")
    def start(payload: dict[str, Any] = Body(...)) -> dict:
        return runner.start(payload)

    @app.post("/api/sessao/comando")
    def command(payload: dict[str, Any] = Body(...)) -> dict:
        return runner.send(payload)

    @app.post("/api/execucao/responder")
    def answer(payload: dict[str, Any] = Body(...)) -> dict:
        runner.answer(str(payload.get("resposta", "")))
        return {"ok": True}

    @app.post("/api/execucao/parar")
    def stop() -> dict:
        runner.stop()
        return {"ok": True}

    @app.post("/api/execucao/pausar")
    def pause() -> dict:
        runner.pause()
        return {"ok": True}

    @app.post("/api/execucao/encerrar")
    def kill() -> dict:
        runner.kill()
        return {"ok": True}

    # -- history -------------------------------------------------------
    @app.get("/api/sessoes")
    def sessions() -> dict:
        return {"sessoes": runs.list_sessions(config().data_dir, runner.active_session())}

    @app.get("/api/sessoes/{command}/{session_id}")
    def session(command: str, session_id: str) -> dict:
        cfg = config()
        folder = runs.session_folder(cfg.data_dir, command, session_id)
        events, _ = runs.read_events(folder, 0, 100_000)
        summary = runs._summarise(events)
        running = runner.active_session() == (command, session_id)
        return {
            "id": session_id,
            "comando": command,
            "status": runs.session_status(summary, running=running),
            "pasta": str(folder),
            **summary,
        }

    @app.get("/api/sessoes/{command}/{session_id}/eventos")
    def events(command: str, session_id: str, after: int = 0, limit: int = 2000) -> dict:
        folder = runs.session_folder(config().data_dir, command, session_id)
        items, position = runs.read_events(folder, max(after, 0), min(max(limit, 1), 5000))
        return {"eventos": items, "proximo": position}

    @app.get("/api/sessoes/{command}/{session_id}/capturas")
    def captures(command: str, session_id: str) -> dict:
        return {"capturas": runs.list_captures(config().data_dir, command, session_id)}

    @app.get("/api/sessoes/{command}/{session_id}/acoes")
    def actions(command: str, session_id: str) -> dict:
        return {"acoes": runs.read_actions(config().data_dir, command, session_id)}

    @app.get("/api/sessoes/{command}/{session_id}/relatorios")
    def reports(command: str, session_id: str) -> dict:
        cfg = config()
        folder = runs.session_folder(cfg.data_dir, command, session_id)
        events, _ = runs.read_events(folder, 0, 100_000)
        start_event = next((e for e in events if e.get("tipo") == "execucao:inicio"), {})
        return runs.read_reports(cfg.download_dir, start_event.get("inicio"), start_event.get("fim"))

    @app.get("/api/sessoes/{command}/{session_id}/log")
    def raw_log(command: str, session_id: str) -> FileResponse:
        folder = runs.session_folder(config().data_dir, command, session_id)
        return FileResponse(folder / "run.log", media_type="text/plain; charset=utf-8", filename=f"{command}-{session_id}.log")

    @app.get("/api/arquivo")
    def file(rel: str) -> FileResponse:
        target = runs.resolve_under(config().data_dir, rel)
        if target.suffix.lower() not in runs.IMAGE_SUFFIXES:
            raise HTTPException(status_code=403, detail="Tipo de arquivo não permitido.")
        return FileResponse(target, headers={"Cache-Control": "private, max-age=3600"})

    # -- settings, doctor, status -------------------------------------
    @app.get("/api/configuracoes")
    def get_settings() -> dict:
        return settings_api.view(root)

    @app.put("/api/configuracoes")
    def put_settings(payload: dict[str, Any] = Body(...)) -> dict:
        return settings_api.validate_and_save(root, payload.get("config", {}))

    @app.get("/api/diagnostico")
    def doctor() -> dict:
        code, data, err = settings_api.run_cli_json(root, ["doctor"])
        return {"codigo": code, "relatorio": data, "erro": err or None, "em": datetime.now().isoformat(timespec="seconds")}

    @app.get("/api/ledger")
    def ledger(limit: int = Query(50, ge=1, le=500)) -> dict:
        code, data, err = settings_api.run_cli_json(root, ["status", "--limit", str(limit)])
        return {"codigo": code, "execucoes": (data or {}).get("runs", []), "erro": err or None}

    # -- front-end -----------------------------------------------------
    if DIST.is_dir():
        if (DIST / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(status_code=404)
            candidate = (DIST / path).resolve()
            if path and DIST.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(DIST / "index.html")

    return app


def serve(
    port: int = 8765,
    open_browser: bool = True,
    explicit_config: Path | None = None,
    host: str | None = None,
) -> int:
    import uvicorn

    host = host or os.environ.get("MEGA_RPA_HOST") or "127.0.0.1"
    app = create_app(Path.cwd(), explicit_config)
    url = f"http://localhost:{port}"
    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"Painel Mega RPA em {url} (escutando em {host}; Ctrl+C para sair)")
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    finally:
        app.state.runner.shutdown()
    return 0

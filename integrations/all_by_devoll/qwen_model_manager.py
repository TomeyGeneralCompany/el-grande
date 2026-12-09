"""In-app management of the Qwen models served by the bundled local Ollama."""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request

OLLAMA_BASE = os.environ.get("EL_GRANDE_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
MODELS = {
    "qwen3:0.6b": {"label": "Qwen3 0.6B — lightest", "size": "about 0.5 GB"},
    "qwen3:1.7b": {"label": "Qwen3 1.7B — compact", "size": "about 1.4 GB"},
    "qwen3:4b": {"label": "Qwen3 4B — balanced", "size": "about 2.5 GB"},
    "qwen3:8b": {"label": "Qwen3 8B — largest", "size": "about 5.2 GB"},
}

_lock = threading.Lock()
_job = {"state": "idle", "model": "", "status": "", "completed": 0, "total": 0, "error": ""}


def _request(path: str, *, data: bytes | None = None, timeout: int = 15):
    req = urllib.request.Request(
        OLLAMA_BASE + path,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def _installed_models() -> list[str]:
    with _request("/api/tags", timeout=5) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return [item.get("name", "") for item in payload.get("models", []) if item.get("name")]


def _runtime_status() -> dict:
    path = os.environ.get("EL_GRANDE_OLLAMA_RUNTIME_STATUS")
    if not path:
        return {"runtime_state": "", "runtime_error": ""}
    try:
        with open(path, encoding="utf-8") as status_file:
            lines = status_file.read().splitlines()
        return {
            "runtime_state": lines[0] if lines else "",
            "runtime_error": lines[1] if len(lines) > 1 else "",
        }
    except OSError:
        return {"runtime_state": "", "runtime_error": ""}


def status() -> dict:
    with _lock:
        job = dict(_job)
    error = ""
    try:
        installed = _installed_models()
    except (OSError, ValueError, urllib.error.URLError) as exc:
        error = str(exc)[:240] or "Ollama did not respond"
        installed = []
    runtime = _runtime_status()
    from office_settings import existing
    selected = (
        existing().get("EL_GRANDE_QWEN_MODEL")
        or os.environ.get("EL_GRANDE_QWEN_MODEL")
        or "qwen3:4b"
    )
    return {
        "models": MODELS,
        "installed": installed,
        "selected": selected,
        "job": job,
        "ollama_error": error,
        **runtime,
    }


def _activate_model(model: str) -> None:
    os.environ["EL_GRANDE_QWEN_MODEL"] = model
    try:
        import qwen_controller
        qwen_controller.MODEL = model
    except ImportError:
        pass
    try:
        import config
        if hasattr(config, "LLM"):
            config.LLM["model"] = model
    except ImportError:
        pass


def _pull_worker(model: str) -> None:
    global _job
    try:
        body = json.dumps({"name": model, "stream": True}).encode("utf-8")
        with _request("/api/pull", data=body, timeout=3600) as response:
            for line in response:
                if not line.strip():
                    continue
                update = json.loads(line.decode("utf-8"))
                with _lock:
                    _job["status"] = str(update.get("status", "Downloading model"))[:120]
                    _job["completed"] = int(update.get("completed") or 0)
                    _job["total"] = int(update.get("total") or 0)
                if update.get("error"):
                    raise RuntimeError(str(update["error"])[:240])
        from office_settings import save
        save({"EL_GRANDE_QWEN_MODEL": model})
        _activate_model(model)
        with _lock:
            _job.update(state="complete", status="Model installed and selected", error="")
    except Exception as exc:
        with _lock:
            _job.update(state="failed", status="Model installation failed", error=str(exc)[:300])


def start_pull(model: str) -> tuple[bool, str]:
    global _job
    if model not in MODELS:
        return False, "Choose one of the listed Qwen3 models."
    try:
        installed = _installed_models()
    except (OSError, ValueError, urllib.error.URLError):
        runtime = _runtime_status()
        detail = runtime.get("runtime_error", "")
        return (
            False,
            "El Grande's bundled Ollama runtime is not ready."
            + (" " + detail if detail else " Start it here, then check again."),
        )
    if model in installed or f"{model}:latest" in installed:
        from office_settings import save
        save({"EL_GRANDE_QWEN_MODEL": model})
        _activate_model(model)
        with _lock:
            _job = {
                "state": "complete",
                "model": model,
                "status": "Model already installed and selected",
                "completed": 1,
                "total": 1,
                "error": "",
            }
        return True, f"{model} is already installed and is now active."
    with _lock:
        if _job["state"] == "running":
            return False, "A model download is already running."
        _job = {
            "state": "running",
            "model": model,
            "status": "Connecting to Ollama",
            "completed": 0,
            "total": 0,
            "error": "",
        }
    thread = threading.Thread(target=_pull_worker, args=(model,), name="qwen-model-pull", daemon=True)
    thread.start()
    return True, "Model download started."

"""Authenticated client for El Grande's local Qwen controller."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8766"
_TRANSIENT_RETRY_DELAYS = (1, 2, 4, 8)


class ControllerUnavailable(RuntimeError):
    pass


def _controller_url() -> str:
    value = os.getenv("EL_GRANDE_CONTROLLER_URL", DEFAULT_URL).strip()
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ControllerUnavailable("Invalid El Grande controller URL")
    host = (parsed.hostname or "").lower()
    token = os.getenv("EL_GRANDE_CONTROLLER_TOKEN", "")
    docker_host = host == "host.docker.internal" and len(token) >= 32
    try:
        addresses = socket.getaddrinfo(parsed.hostname or "", parsed.port or 80)
        resolved = [ipaddress.ip_address(item[4][0]) for item in addresses]
    except (OSError, ValueError) as exc:
        raise ControllerUnavailable("El Grande controller is unavailable") from exc
    if not resolved or any(not addr.is_loopback for addr in resolved):
        if not docker_host or any(not (addr.is_private and not addr.is_multicast and not addr.is_reserved) for addr in resolved):
            raise ControllerUnavailable("Controller URL must resolve to loopback or the private Docker host gateway")
    if len(token) < 32:
        raise ControllerUnavailable("Configure the shared El Grande controller token")
    return value.rstrip("/")


def _headers() -> dict[str, str]:
    token = os.getenv("EL_GRANDE_CONTROLLER_TOKEN", "")
    if len(token) < 32:
        raise ControllerUnavailable("Configure the shared El Grande controller token")
    return {"Authorization": "Bearer " + token, "Accept": "application/json"}


def complete_json(*, service: str, operation: str, system_prompt: str,
                  source_text: str, output_schema: dict,
                  max_output_tokens: int = 1024, paragraph_plan: dict | None = None,
                  task_id: str | None = None, timeout: int = 7200) -> dict:
    payload = {"service": service, "operation": operation, "system_prompt": system_prompt,
               "source_text": source_text, "output_schema": output_schema,
               "max_output_tokens": max_output_tokens}
    if paragraph_plan:
        payload["paragraph_plan"] = paragraph_plan
    payload["task_id"] = task_id or f"{service}:" + hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    headers = _headers()
    headers["Content-Type"] = "application/json"
    request = urllib.request.Request(_controller_url() + "/v1/tasks", data=json.dumps(payload, ensure_ascii=False).encode(), headers=headers, method="POST")
    result = None
    for attempt in range(len(_TRANSIENT_RETRY_DELAYS) + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.load(response)
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read(1000).decode("utf-8", "replace").strip()
            message = f"Qwen controller returned HTTP {exc.code}"
            if detail:
                message += f": {detail}"
            # HTTP 422 from a well-formed task means the controller retained
            # the stage cursor but Qwen's current unit did not pass its local
            # schema/evidence/paragraph checks. Re-submit the same task ID so
            # the controller retries that exact unit without advancing it.
            if exc.code == 422 and attempt < 2:
                time.sleep(0.5 * (2 ** attempt))
                continue
            if exc.code in {502, 503, 504} and attempt < len(_TRANSIENT_RETRY_DELAYS):
                time.sleep(_TRANSIENT_RETRY_DELAYS[attempt])
                continue
            if exc.code in {502, 503, 504}:
                message += f" after {attempt + 1} attempts"
            raise ControllerUnavailable(message) from exc
        except (OSError, urllib.error.URLError, TimeoutError) as exc:
            if attempt < len(_TRANSIENT_RETRY_DELAYS):
                time.sleep(_TRANSIENT_RETRY_DELAYS[attempt])
                continue
            detail = str(getattr(exc, "reason", exc)) or type(exc).__name__
            raise ControllerUnavailable(
                f"Qwen controller connection failed after {attempt + 1} attempts: {detail}") from exc
        except json.JSONDecodeError as exc:
            raise ControllerUnavailable("Qwen controller returned invalid JSON") from exc
    if result is None:
        raise ControllerUnavailable("Qwen controller request failed without a response")
    if result.get("stage") != "COMPLETE" or not isinstance(result.get("result"), dict):
        raise ControllerUnavailable("Controller did not return a completed task")
    return result["result"]


def complete_json_text(*, service: str, operation: str, system_prompt: str,
                       source_text: str, max_output_tokens: int = 1024,
                       task_id: str | None = None, timeout: int = 7200) -> str:
    result = complete_json(service=service, operation=operation, system_prompt=system_prompt,
        source_text=source_text, max_output_tokens=max_output_tokens, task_id=task_id,
        timeout=timeout, output_schema={"type":"object","properties":{"response":{"type":"string","minLength":1}},
        "required":["response"],"additionalProperties":False})
    value = result.get("response")
    if not isinstance(value, str) or not value.strip():
        raise ControllerUnavailable("Controller returned no text")
    return value


def controller_health(timeout: int = 3) -> dict:
    request = urllib.request.Request(_controller_url() + "/health", headers=_headers(), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.load(response)
    except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ControllerUnavailable("El Grande Qwen controller health check failed") from exc
    if result.get("ok") is not True or result.get("model") != "qwen3:4b":
        raise ControllerUnavailable("Required local Qwen model is not ready")
    return result

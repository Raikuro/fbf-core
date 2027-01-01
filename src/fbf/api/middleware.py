"""What every request goes through: the checks of D060, the body limit, and unexpected errors."""

from __future__ import annotations

import json
import logging
import traceback
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fbf.api.answers import error_answer
from fbf.api.database import redact

_MAX_BODY_BYTES = 1024 * 1024
_BODY_ROUTES = frozenset({"/definitions", "/estimates", "/runs"})
_CSV_BODY_ROUTES = frozenset({"/files"})
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})

_log = logging.getLogger("fbf.api.middleware")


def _is_local_host(value: str | None) -> bool:
    if value is None:
        return False
    host = value.strip().lower()
    if not host or host.startswith("["):
        return False
    if host.count(":") == 1:
        name, port = host.rsplit(":", 1)
        if not port.isdigit():
            return False
    elif ":" in host:
        return False
    else:
        name = host
    return name in _LOCAL_HOSTS


def _is_local_origin(value: str | None) -> bool:
    if value is None:
        return False
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return False
    if parts.scheme not in {"http", "https"}:
        return False
    if parts.username is not None or parts.password is not None:
        return False
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        return False
    if port is not None and not (1 <= port <= 65535):
        return False
    return parts.hostname in _LOCAL_HOSTS


def _is_json_content_type(value: str | None) -> bool:
    if value is None:
        return False
    return value.split(";", 1)[0].strip().lower() == "application/json"


def _is_csv_content_type(value: str | None) -> bool:
    if value is None:
        return False
    return value.split(";", 1)[0].strip().lower() == "text/csv"


async def _send_error(send: Send, status: int, code: str, message: str) -> None:
    body = json.dumps(error_answer(code, message)).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class LocalOnlyMiddleware:
    """Refuse foreign hosts and origins, and bodies over the limit. Answer unexpected errors.

    Unexpected errors end here. If they went on, the server would log them again with their
    text as it is, which could hold the password of the database.
    """

    def __init__(self, app: ASGIApp, database_url: str) -> None:
        self.app = app
        self.database_url = database_url

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self._check(scope, receive, tracked_send)
        except Exception as error:
            trace = "".join(traceback.format_exception(error))
            _log.error("unexpected error:\n%s", redact(trace, self.database_url))
            if not started:
                await _send_error(send, 500, "internal_error", "internal server error")

    async def _check(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers: dict[str, str] = {}
        for raw_name, raw_value in scope.get("headers", []):
            headers[raw_name.decode("latin-1").lower()] = raw_value.decode("latin-1")
        if not _is_local_host(headers.get("host")):
            await _send_error(send, 403, "forbidden_host", "the Host is not local")
            return
        method = scope.get("method", "GET")
        path = scope.get("path", "")
        if (
            method in {"POST", "PUT", "PATCH", "DELETE"}
            and "origin" in headers
            and not _is_local_origin(headers.get("origin"))
        ):
            await _send_error(send, 403, "forbidden_origin", "the Origin is not local")
            return
        if method == "POST" and path in _BODY_ROUTES and not _is_json_content_type(
            headers.get("content-type")
        ):
            await _send_error(
                send, 415, "unsupported_media_type", "Content-Type must be application/json"
            )
            return
        if method == "POST" and path in _CSV_BODY_ROUTES and not _is_csv_content_type(
            headers.get("content-type")
        ):
            await _send_error(
                send, 415, "unsupported_media_type", "Content-Type must be text/csv"
            )
            return
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > _MAX_BODY_BYTES:
                    await _send_error(send, 413, "payload_too_large", "the body is too large")
                    return
            except ValueError:
                pass
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > _MAX_BODY_BYTES:
                await _send_error(send, 413, "payload_too_large", "the body is too large")
                return
            if not message.get("more_body", False):
                break
        replayed = False
        buffered = bytes(body)

        async def replay_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": buffered, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)

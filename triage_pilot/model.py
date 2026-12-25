"""Asks a model for a fix. Any server that uses the OpenAI chat format will do."""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import truststore

MAX_ANSWER_BYTES = 5_000_000


class ModelError(Exception):
    """The model could not be asked."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following a redirect would hand your key to another server."""

    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Model:
    base_url: str = "http://127.0.0.1:11434/v1"
    name: str = "qwen3:8b"
    key: str = field(default="", repr=False)
    seconds: float = 300

    @classmethod
    def from_env(cls) -> Model:
        return cls(
            base_url=os.environ.get("TRIAGE_PILOT_BASE_URL", cls.base_url).rstrip("/"),
            name=os.environ.get("TRIAGE_PILOT_MODEL", cls.name),
            key=os.environ.get("TRIAGE_PILOT_API_KEY", "").strip(),
        )

    @property
    def host(self) -> str:
        return urlsplit(self.base_url).hostname or ""

    @property
    def is_local(self) -> bool:
        return self.host in {"127.0.0.1", "localhost", "::1"}

    def ask(self, messages: list[dict[str, str]]) -> str:
        scheme = urlsplit(self.base_url).scheme
        if scheme != "https" and not (scheme == "http" and self.is_local):
            raise ModelError(f"{self.base_url} must start with https://, so nobody can read along.")
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        body = json.dumps({"model": self.name, "messages": messages, "temperature": 0}).encode()
        request = urllib.request.Request(f"{self.base_url}/chat/completions", body, headers)
        secure = urllib.request.HTTPSHandler(context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
        try:
            with urllib.request.build_opener(_NoRedirects, secure).open(request, timeout=self.seconds) as response:
                answer = json.loads(response.read(MAX_ANSWER_BYTES))
            return str(answer["choices"][0]["message"]["content"] or "")
        except urllib.error.HTTPError as exc:
            detail = exc.read(500).decode("utf-8", "replace")
            raise ModelError(f"{self.host} answered {exc.code}. {detail}") from exc
        except (OSError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelError(f"No usable answer from {self.base_url}: {exc}") from exc

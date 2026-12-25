"""Asks a model for a fix. Any server that uses the OpenAI chat format will do."""

from __future__ import annotations

import json
import os
import re
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import truststore

MAX_ANSWER_BYTES = 5_000_000

# A model reads text in tokens, and in code one token is 3 to 4 characters long. A server that
# counts far fewer tokens than the text needs has thrown some of the text away.
MOST_LETTERS_PER_TOKEN = 6

NO_ROOM = ("The model has too little room for this project. Give it more: the README says how, "
           "under \"Give the model room\".")


class ModelError(Exception):
    """The model could not be asked."""


class Unfinished(ModelError):
    """The model was there, but its answer never came to an end. Asking again can help."""


def text_size(messages: list[dict[str, str]]) -> int:
    """The length of a question. Repeated spaces and signs count once, as they cost next to no tokens."""
    text = "".join(m["content"] for m in messages)
    return len(re.sub(r"(\W)\1+", r"\1", text))


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following a redirect would hand your key to another server."""

    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Model:
    base_url: str = "http://127.0.0.1:11434/v1"
    name: str = "qwen3.5:9b"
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
        # There is no temperature here, because a model knows its own best setting. With 0, a
        # small thinking model went round in circles and never answered.
        body = json.dumps({"model": self.name, "messages": messages}).encode()
        request = urllib.request.Request(f"{self.base_url}/chat/completions", body, headers)
        secure = urllib.request.HTTPSHandler(context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
        try:
            with urllib.request.build_opener(_NoRedirects, secure).open(request, timeout=self.seconds) as response:
                answer = json.loads(response.read(MAX_ANSWER_BYTES))
            choice = answer["choices"][0]
            text = str(choice["message"]["content"] or "")
            seen = int((answer.get("usage") or {}).get("prompt_tokens") or 0)
        except urllib.error.HTTPError as exc:
            detail = exc.read(500).decode("utf-8", "replace")
            if exc.code == 400 and "context" in detail:
                raise ModelError(NO_ROOM) from exc
            raise ModelError(f"{self.host} answered {exc.code}. {detail}") from exc
        except TimeoutError as exc:
            raise Unfinished(f"The model did not finish its answer in {self.seconds:g} seconds.") from exc
        except (OSError, KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            raise ModelError(f"No usable answer from {self.base_url}: {exc}") from exc
        # Ollama can throw away the start of a long question without a word. The rules are at
        # the start, so whatever comes back is a guess.
        if seen and text_size(messages) > MOST_LETTERS_PER_TOKEN * seen:
            raise ModelError(NO_ROOM)
        if choice.get("finish_reason") == "length":
            raise Unfinished("The model ran out of room in the middle of its answer.")
        return text

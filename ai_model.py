"""
Divya's Collection — real language model for the admin product box.
--------------------------------------------------------------------------
The owner (or her mother) types or pastes a saree description, and this
module asks a real model to turn it into product fields. It speaks the
OpenAI-compatible chat-completions protocol, which one endpoint covers for:

    OpenAI            https://api.openai.com/v1
    Google Gemini     https://generativelanguage.googleapis.com/v1beta/openai
    Groq / Together   their /v1 endpoint
    Ollama (free, local)  http://localhost:11434/v1     (no key needed)

Configure it with environment variables, or with a `.env` file sitting next
to main.py (it is read automatically, no extra package required):

    AI_BASE_URL=https://api.openai.com/v1
    AI_API_KEY=sk-...
    AI_MODEL=gpt-4o-mini
    AI_TIMEOUT=25

Leaving them empty keeps the built-in offline parser — the feature never
stops working because a key is missing, and a failed request falls back to
the offline parser instead of showing the owner an error.

Every model call goes through ``call_gemini_with_retry``: a busy provider
(503 / 429 / "unavailable" / "overloaded" / a timeout) is retried up to
four times with a 2, 4, 8 second backoff before the shop gives up and uses
the offline parser. A wrong key or a wrong model name is never retried — it
fails at once, because waiting cannot fix it.

The retry is written with the standard library on purpose: this module is
imported by main.py at startup, so a package that is missing from
requirements.txt would stop the whole shop from booting.

Nothing here is imported by the storefront pages; only the admin box uses it.
"""

from __future__ import annotations

import functools
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List

try:
    # Pinned in requirements.txt (`pip install -r requirements.txt`).
    from tenacity import retry, retry_if_exception, stop_after_attempt, stop_after_delay, wait_exponential

    HAS_TENACITY = True
except ImportError:  # keeps the shop booting even if the package is missing
    HAS_TENACITY = False

    class _StopRule:
        """Stand-in for tenacity's stop_* objects, so `a | b` still works."""

        def __init__(self, kind, value):
            self.kind = kind
            self.value = value

        def __or__(self, other):
            return _StopRule("any", (self, other))

        def rules(self):
            if self.kind == "any":
                collected = []
                for part in self.value:
                    collected.extend(part.rules())
                return collected
            return [self]

    def stop_after_attempt(max_attempt_number: int):
        return _StopRule("attempts", max_attempt_number)

    def stop_after_delay(max_delay: float):
        return _StopRule("delay", max_delay)

    def wait_exponential(multiplier: float = 1, min: float = 0, max: float = None):
        return ("exponential", multiplier, min, max)

    def retry_if_exception(predicate):
        return ("if_exception", predicate)

    def retry(*, stop, wait, retry, reraise: bool = False):
        """Small stand-in for tenacity's decorator — same four keywords."""

        def decorator(function):
            @functools.wraps(function)
            def wrapper(*args, **kwargs):
                rules = stop.rules() if isinstance(stop, _StopRule) else []
                max_attempts = min([r.value for r in rules if r.kind == "attempts"] or [10 ** 6])
                max_total = min([r.value for r in rules if r.kind == "delay"] or [10 ** 6])
                deadline = time.monotonic() + max_total
                attempt = 1
                while True:
                    try:
                        return function(*args, **kwargs)
                    except Exception as exc:  # noqa: BLE001 - the predicate decides
                        might_retry = retry[1](exc) if isinstance(retry, tuple) else True
                        if attempt >= max_attempts or not might_retry or time.monotonic() >= deadline:
                            raise
                        _, multiplier, minimum, maximum = wait
                        delay = max(minimum, multiplier * (2 ** (attempt - 1)))
                        if maximum is not None:
                            delay = min(maximum, delay)
                        time.sleep(delay)
                        attempt += 1

            return wrapper

        return decorator


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILES = (".env", "ai_model.env")
VARIABLES = ("AI_BASE_URL", "AI_API_KEY", "AI_MODEL", "AI_TIMEOUT")
ALLOWED = {
    "fabric": ["Silk", "Cotton", "Organza", "Georgette", "Chiffon", "Linen"],
    "work_type": ["Zari", "Embroidery", "Handwork", "Printed", "Plain / Woven"],
    "occasion": ["Festive", "Wedding", "Party", "Daily Wear"],
    "tags": ["New Arrival", "Bestseller", "Trending"],
}

# How many times a busy provider is tried, and how long we wait between tries.
RETRY_ATTEMPTS = 4
RETRY_BASE_DELAY = 2.0      # seconds: 2s, 4s, 8s
RETRY_MAX_DELAY = 10.0
RETRY_MAX_TOTAL = 45.0      # seconds: never hold the owner's screen longer than this

class ModelUnavailable(Exception):
    """Raised when a model is configured but the call could not be completed."""


class RetryableModelError(Exception):
    """Internal: a failure worth another attempt (503, 429, timeout, dropped link).

    It is converted to ModelUnavailable once the retries are used up, so the
    rest of the app only ever sees ModelUnavailable.
    """


def _status_of(exc: Exception) -> int:
    for attribute in ("code", "status_code", "status"):
        value = getattr(exc, attribute, None)
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    match = re.search(r"\b([45]\d\d)\b", str(exc))
    return int(match.group(1)) if match else 0


def _is_retryable_503(exc: Exception) -> bool:
    """True when the provider was busy, False when the request itself is wrong.

    503 / 429 / 500 / 502 / 504, "unavailable", "overloaded" and a timeout are
    worth another attempt. A wrong key or an unknown model is not: waiting
    cannot fix those, so they are raised at once.
    """
    if isinstance(exc, RetryableModelError):
        return True
    if isinstance(exc, ModelUnavailable):
        return False
    status = _status_of(exc)
    if status in (429, 500, 502, 503, 504):
        return True
    if status:
        return False
    if isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return True

    msg = str(exc).lower()
    return (
        "503" in msg
        or "429" in msg
        or "unavailable" in msg
        or "overloaded" in msg
        or "timed out" in msg
        or "took too long" in msg
        or getattr(exc, "code", None) == 503
        or getattr(exc, "status_code", None) == 503
    )


@retry(
    stop=stop_after_attempt(RETRY_ATTEMPTS) | stop_after_delay(RETRY_MAX_TOTAL),
    wait=wait_exponential(multiplier=RETRY_BASE_DELAY, min=RETRY_BASE_DELAY, max=RETRY_MAX_DELAY),
    retry=retry_if_exception(_is_retryable_503),
    reraise=True,
)
def call_gemini_with_retry(api_fn, *args, **kwargs):
    """Call a model function, retrying it while the provider is busy.

    Works with any callable, so both styles are covered:

        response = call_gemini_with_retry(
            client.models.generate_content,
            model=model_name,
            contents=prompt,
        )

        body = call_gemini_with_retry(self._send, request, timeout)
    """
    return api_fn(*args, **kwargs)


def _load_env_files() -> None:
    """Read simple KEY=VALUE lines from .env; never overwrites real env vars."""
    for name in ENV_FILES:
        path = os.path.join(BASE_DIR, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    if key and value and not os.environ.get(key):
                        os.environ[key] = value
        except OSError:
            continue


def settings() -> Dict[str, Any]:
    """Current connection settings (never exposes the key)."""
    _load_env_files()
    # Explicitly check os.environ for every call to ensure we don't rely on cached or stale state
    base_url = (os.environ.get("AI_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or "").strip()
    api_key = (os.environ.get("AI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    model = (os.environ.get("AI_MODEL") or os.environ.get("OPENAI_MODEL") or "").strip()

    # Debug print - this will show up in your Render Logs!
    print(f"DEBUG AI SETTINGS: base_url={base_url}, model={model}, has_key={bool(api_key)}")

    try:
        timeout = float(os.environ.get("AI_TIMEOUT") or 25)
    except ValueError:
        timeout = 25.0
    return {"base_url": base_url.rstrip("/"), "api_key": api_key, "model": model, "timeout": timeout}


def configured() -> bool:
    return bool(settings()["base_url"] and settings()["model"])


def _provider_label(base_url: str) -> str:
    host = re.sub(r"^https?://", "", base_url).split("/")[0].lower()
    if not host:
        return "Not connected"
    if "localhost" in host or "127.0.0.1" in host:
        return "Local model"
    for needle, label in (
        ("openai.com", "OpenAI"),
        ("googleapis.com", "Google Gemini"),
        ("groq.com", "Groq"),
        ("together.xyz", "Together AI"),
        ("openrouter.ai", "OpenRouter"),
        ("anthropic.com", "Anthropic"),
        ("mistral.ai", "Mistral"),
    ):
        if needle in host:
            return label
    return host


def status() -> Dict[str, Any]:
    """What the admin panel shows: is a model connected, which one, where."""
    config = settings()
    ready = bool(config["base_url"] and config["model"])
    return {
        "configured": ready,
        "provider": _provider_label(config["base_url"]) if ready else "Not connected",
        "model": config["model"],
        "has_key": bool(config["api_key"]),
        "label": (
            f"{_provider_label(config['base_url'])} · {config['model']}" if ready else "Offline parser (no model connected)"
        ),
    }


SYSTEM_PROMPT = """You convert short saree descriptions from an Indian saree shop into product data.

Return ONLY a JSON object, no prose, in this exact shape:
{"products": [{
  "title": "short selling title, max 90 characters",
  "description": "one or two sentences about the weave, border and feel",
  "price": integer rupees (selling price),
  "mrp": integer rupees (must be >= price; if no MRP is given use the price),
  "stock": integer pieces (default 5),
  "fabric": one of __FABRIC__,
  "color": "main colour, title case",
  "variants": ["other colours mentioned, title case"],
  "work_type": one of __WORK__,
  "occasion": one of __OCCASION__,
  "tags": one of __TAGS__
}]}

Rules:
- One product per saree. A description of one saree returns one item; a list returns one item per saree.
- Never invent a fabric, occasion or discount that the text does not support: pick the closest allowed value.
- Indian number shorthand: 8.5k = 8500. Ignore phone numbers, sizes and quantities that are not stock.
- Keep the shop's own wording for the title where it is clear.
"""


def _prompt(expect_list: bool) -> str:
    # Plain replacement, not str.format: the JSON braces above are literal.
    rules = (
        SYSTEM_PROMPT.replace("__FABRIC__", ", ".join(ALLOWED["fabric"]))
        .replace("__WORK__", ", ".join(ALLOWED["work_type"]))
        .replace("__OCCASION__", ", ".join(ALLOWED["occasion"]))
        .replace("__TAGS__", ", ".join(ALLOWED["tags"]))
    )
    if expect_list:
        rules += "\nThe text below may hold several sarees; return every one of them."
    return rules


def _extract_json(raw: str) -> Any:
    """Pull the first JSON object or array out of a model reply."""
    if not raw:
        raise ModelUnavailable("The model sent an empty answer.")
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ModelUnavailable("The model answer was not valid JSON.")


def _send(request: urllib.request.Request, timeout: float) -> str:
    """One HTTP attempt. Busy-provider answers are marked as worth a retry."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001 - the detail is best effort
            pass
        message = f"The model service answered {exc.code}. {detail}".strip()
        if _is_retryable_503(exc):
            raise RetryableModelError(message) from exc
        raise ModelUnavailable(message) from exc
    except urllib.error.URLError as exc:
        raise RetryableModelError(f"Could not reach the model service ({exc.reason}).") from exc
    except TimeoutError as exc:
        raise RetryableModelError("The model service took too long to answer.") from exc


def _call(text: str, expect_list: bool) -> Any:
    config = settings()
    if not (config["base_url"] and config["model"]):
        raise ModelUnavailable("No model is configured.")

    payload = {
        "model": config["model"],
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _prompt(expect_list)},
            {"role": "user", "content": text[:4000]},
        ],
        "response_format": {"type": "json_object"},
    }
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        config["base_url"] + "/chat/completions",
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "DivyasCollection/1.0",
            **({"Authorization": "Bearer " + config["api_key"]} if config["api_key"] else {}),
        },
    )

    try:
        body = call_gemini_with_retry(_send, request, config["timeout"])
    except ModelUnavailable:
        raise
    except RetryableModelError as exc:
        raise ModelUnavailable(
            f"{exc} Gave up after {RETRY_ATTEMPTS} tries; the shop used the offline parser instead."
        ) from exc
    except Exception as exc:  # noqa: BLE001 - a network surprise must not crash the panel
        raise ModelUnavailable(f"The model call failed ({exc}).") from exc

    try:
        envelope = json.loads(body)
        content = envelope["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ModelUnavailable("The model service sent an unexpected reply.") from exc
    return _extract_json(content)


def parse_products(text: str, expect_list: bool = False) -> List[Dict[str, Any]]:
    """Ask the model for product fields.

    Returns a list of raw dictionaries (validation lives in main.py, which owns
    the shop's allowed values and defaults). Raises ModelUnavailable on any
    problem so the caller can fall back to the offline parser.
    """
    answer = _call(text, expect_list)
    items: List[Any]
    if isinstance(answer, dict):
        if isinstance(answer.get("products"), list):
            items = answer["products"]
        elif isinstance(answer.get("items"), list):
            items = answer["items"]
        else:
            items = [answer]
    elif isinstance(answer, list):
        items = answer
    else:
        raise ModelUnavailable("The model did not return product data.")

    cleaned = [item for item in items if isinstance(item, dict)]
    if not cleaned:
        raise ModelUnavailable("The model returned no products.")
    return cleaned[:20]


def test() -> Dict[str, Any]:
    """Round-trip used by the 'Test connection' button in /admin."""
    sample = "red Kanjivaram silk, temple border, ₹8,500, MRP 11,000, 3 in stock"
    started = time.time()
    try:
        items = parse_products(sample, expect_list=False)
        return {
            "ok": True,
            "ms": int((time.time() - started) * 1000),
            "items": items,
            **status(),
        }
    except ModelUnavailable as exc:
        return {"ok": False, "ms": int((time.time() - started) * 1000), "message": str(exc), **status()}
    except Exception as exc:  # noqa: BLE001 - a test must never crash the panel
        return {"ok": False, "ms": int((time.time() - started) * 1000), "message": str(exc), **status()}


if __name__ == "__main__":
    print(json.dumps(status(), indent=2))
    if configured():
        print(json.dumps(test(), indent=2))

"""The one door to the model service: structured output, a response cache and a call record.

Two services, chosen by settings.yaml `provider` (or the environment variable ANNOTATE_PROVIDER):
`openrouter` is the OpenAI-compatible service in `gateway`; `anthropic` is the Claude API, called
with its own SDK. A model keeps one name in settings.yaml `models` whichever service answers, so
both share the cache and the run folder; calls.jsonl records which service answered.

Every call is cached under a hash of everything that shapes the answer (model, messages,
schema, parameters, repeat index), so re-running a step costs nothing and returns the same
answer. `repeat` > 0 asks the same question again on purpose, for the consistency report.
Every call, cached or not, is appended to the article's calls.jsonl.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError

from .config import path, priced, settings, shared_cache


class GatewayError(RuntimeError):
    pass


class RequestRefused(GatewayError):
    """The service is up and refused this one request (too long, malformed): the next article
    may well go through, so a batch records it and goes on."""


class MapKept(RuntimeError):
    """The article already has an official map and mapping it again would need the model, so
    it would come out different: the saved map is kept unless the run says --rerun."""


# Set by pipeline.run while it re-builds an article that already has an official map: a
# question with no saved answer then stops the run with this message, and nothing is replaced.
KEEP: str | None = None

# New model calls made by this process: what a batch's --budget counts, failed articles included.
SPENT = {"usd": 0.0, "unpriced": 0}


def _refused(model: str, e: APIStatusError) -> GatewayError:
    """A plain reason, without the key details the Gateway puts in its message."""
    msg = str(e.message)
    if "budget" in msg.lower():
        m = re.search(r"Current cost: ([\d.]+), Max budget: ([\d.]+)", msg)
        spent = f" (spent ${float(m.group(1)):.2f} of ${float(m.group(2)):.2f})" if m else ""
        return GatewayError(f"the key's budget is used up{spent}; run again after it resets "
                            "or with a higher budget")
    if e.status_code == 402 or "credit" in msg.lower():
        return GatewayError("the account's credit is used up; top it up, then run the same "
                            "command again (finished steps come from the cache)")
    clean = re.sub(r"Key=\S+|sk-\S+", "[key]", msg)
    kind = RequestRefused if e.status_code in (400, 413, 422) else GatewayError
    return kind(f"{model}: the Gateway refused the request ({e.status_code}): {clean[:300]}")


def provider() -> str:
    p = (os.environ.get("ANNOTATE_PROVIDER") or settings().get("provider") or "openrouter").strip().lower()
    if p not in ("openrouter", "anthropic"):
        raise GatewayError(f"unknown provider {p!r}: use openrouter or anthropic")
    return p


def _unreachable(where: str) -> str:
    return f"{where} is not reachable; check the network (a gateway behind a VPN needs the VPN on)"


def _key(env: str) -> str:
    k = os.environ.get(env, "")
    if not k and os.name == "nt":                 # set with setx, not yet in this shell
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as h:
                k = winreg.QueryValueEx(h, env)[0]
        except OSError:
            k = ""
    if not k.strip():
        raise GatewayError(f"the API key is not set: put it in the environment variable {env}")
    return k.strip()


def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def strict_schema(model_cls) -> dict:
    """Pydantic JSON schema with $refs inlined, which every provider behind the Gateway accepts."""
    schema = model_cls.model_json_schema()
    defs = schema.pop("$defs", {})

    def walk(x):
        if isinstance(x, dict):
            if "$ref" in x:
                return walk(defs[x["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in x.items() if k != "title"}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x
    return walk(schema)


class Gateway:
    def __init__(self, calls_file: Path):
        self._client = None
        self._claude = None
        self.calls_file = calls_file
        self.cache = path("cache")
        self._checked = False

    @property
    def client(self) -> OpenAI:
        if self._client is None:                       # only when a call is not in the cache
            g = settings()["gateway"]
            self._client = OpenAI(base_url=g["base_url"], api_key=_key(g["key_env"]),
                                  timeout=g.get("timeout_s", 600), max_retries=5)
        return self._client

    def check(self) -> None:
        """Fail early and plainly when the service is out of reach."""
        try:
            self.client.with_options(timeout=15, max_retries=0).models.list()
        except (APIConnectionError, APITimeoutError) as e:
            raise GatewayError(_unreachable(settings()["gateway"]["base_url"])) from e
        except APIStatusError as e:
            raise _refused("models", e) from e

    @staticmethod
    def key(model: str, messages: list[dict], schema, params: dict | None, repeat: int = 0) -> str:
        """The name a call's answer is saved under: the same question always has the same one."""
        if not isinstance(schema, dict):
            schema = strict_schema(schema)
        extra = settings()["gateway"].get("extra_body") or {}
        return sha({"model": model, "messages": messages, "schema": schema,
                    "params": dict(params or {}), "extra": extra, "repeat": repeat})

    def saved(self, key: str) -> bool:
        return any((d / f"{key}.json").exists() for d in (self.cache, shared_cache()))

    def ask(self, *, step: str, model: str, messages: list[dict], schema,
            params: dict | None = None, repeat: int = 0) -> tuple[str, dict]:
        """Returns (raw JSON text, record). Validation is the caller's job, so it can retry.
        `schema` is a Pydantic model class, or a ready JSON schema dict (label_facets builds one)."""
        params = dict(params or {})
        name = getattr(schema, "__name__", step)
        if not isinstance(schema, dict):
            schema = strict_schema(schema)
        rf = {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}
        extra = settings()["gateway"].get("extra_body") or {}
        key = self.key(model, messages, schema, params, repeat)
        rec = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "step": step,
               "model": model, "params": params, "repeat": repeat, "key": key,
               "prompt_sha": sha(messages), "schema_sha": sha(schema)}
        hit = self.cache / f"{key}.json"
        found = next((f for f in (hit, shared_cache() / hit.name) if f.exists()), None)
        if found:
            cached = json.loads(found.read_text(encoding="utf-8"))
            rec.update(cached["record"], cached=True)
            self._log(rec, cached["text"])
            return cached["text"], rec

        if KEEP:
            raise MapKept(KEEP)
        via = provider()
        rec["provider"] = via
        t0 = time.time()
        text, got = (self._claude_call if via == "anthropic" else self._openai_call)(
            model, messages, schema, rf, extra, params)
        rec.update(cached=False, seconds=round(time.time() - t0, 1), **got)
        if rec.get("cost_usd") is None:                # the Claude API reports tokens, not money
            rec["cost_usd"] = priced(model, rec.get("tokens_in"), rec.get("tokens_out"))
        if rec["cost_usd"] is None:
            SPENT["unpriced"] += 1
        else:
            SPENT["usd"] += rec["cost_usd"]
        self.cache.mkdir(parents=True, exist_ok=True)
        if "error" not in rec:
            keep = {k: rec[k] for k in ("provider", "request_id", "served_model", "finish",
                                        "tokens_in", "tokens_out", "cost_usd", "seconds")}
            hit.write_text(json.dumps({"record": keep, "text": text}, ensure_ascii=False),
                           encoding="utf-8")
        self._log(rec, text)
        return text, rec

    def _openai_call(self, model, messages, schema, rf, extra, params) -> tuple[str, dict]:
        if not self._checked:                          # only when the network is really needed
            self.check()
            self._checked = True
        try:
            raw = self.client.chat.completions.with_raw_response.create(
                model=model, messages=messages, response_format=rf,
                **({"extra_body": extra} if extra else {}), **params)
        except RateLimitError as e:
            raise GatewayError(f"{model}: rate or daily limit reached ({e}); run the same command "
                               "again later and it resumes from the last finished step") from e
        except (APIConnectionError, APITimeoutError) as e:
            raise GatewayError(_unreachable(settings()["gateway"]["base_url"])) from e
        except APIStatusError as e:
            raise _refused(model, e) from e
        resp = raw.parse()
        choice = resp.choices[0]
        text = choice.message.content or ""
        u = resp.usage
        cost = raw.headers.get("x-litellm-response-cost")             # a LiteLLM gateway
        if cost is None and u is not None:                              # OpenRouter usage accounting
            cost = getattr(u, "cost", None)
            if cost is None:
                cost = (getattr(u, "model_extra", None) or {}).get("cost")
        got = dict(request_id=raw.headers.get("x-request-id") or resp.id,
                   served_model=resp.model, finish=choice.finish_reason,
                   tokens_in=getattr(u, "prompt_tokens", 0), tokens_out=getattr(u, "completion_tokens", 0),
                   cost_usd=float(cost) if cost is not None else None)
        if choice.finish_reason == "length":
            got["error"] = "the answer was cut off at max_tokens; make it shorter"
        elif choice.finish_reason not in ("stop", None) or not text.strip():
            got["error"] = f"no usable answer (finish: {choice.finish_reason}, {len(text)} characters)"
        return text, got

    def _claude_call(self, model, messages, schema, rf, extra, params) -> tuple[str, dict]:
        """The same question through the Claude API. `rf` and `extra` belong to the other service.
        No fallback to another model on a refusal: the run folder is named for the model."""
        import anthropic                               # only needed for this provider
        cfg = settings().get("anthropic") or {}
        name = (cfg.get("models") or {}).get(model)
        if not name:
            raise GatewayError(f"{model} has no Claude API name: add it under settings.yaml "
                               "anthropic.models, or use provider openrouter")
        unknown = set(params) - {"max_tokens", "reasoning_effort"}
        if unknown:
            raise GatewayError(f"settings.yaml params {sorted(unknown)} have no Claude API equivalent here")
        if self._claude is None:
            self._claude = anthropic.Anthropic(api_key=_key(cfg.get("key_env", "ANTHROPIC_API_KEY")),
                                               timeout=cfg.get("timeout_s", 600), max_retries=5)
        out = {"format": {"type": "json_schema", "schema": schema}}
        if params.get("reasoning_effort"):
            out["effort"] = params["reasoning_effort"]
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        try:
            resp = self._claude.messages.create(
                model=name, max_tokens=params.get("max_tokens", 16000), output_config=out,
                messages=[m for m in messages if m["role"] != "system"],
                **({"system": system} if system else {}))
        except anthropic.RateLimitError as e:
            raise GatewayError(f"{model}: rate limit reached ({e}); run the same command "
                               "again later and it resumes from the last finished step") from e
        except anthropic.APIConnectionError as e:      # includes timeouts
            raise GatewayError(_unreachable("the Claude API")) from e
        except anthropic.APIStatusError as e:
            raise _refused(model, e) from e
        text = "".join(b.text for b in resp.content if b.type == "text")
        u = resp.usage
        tokens_in = sum(getattr(u, k, 0) or 0 for k in
                        ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        got = dict(request_id=resp._request_id or resp.id, served_model=resp.model,
                   finish={"max_tokens": "length", "end_turn": "stop"}.get(resp.stop_reason, resp.stop_reason),
                   tokens_in=tokens_in, tokens_out=u.output_tokens,   # finish in the other service's words
                   cost_usd=None)                      # this service reports tokens, not cost
        if resp.stop_reason == "max_tokens":
            got["error"] = "the answer was cut off at max_tokens; make it shorter"
        elif resp.stop_reason == "refusal":
            d = getattr(resp, "stop_details", None)
            got["error"] = f"the model declined the request ({getattr(d, 'category', None) or 'no category'})"
        elif resp.stop_reason != "end_turn" or not text.strip():
            got["error"] = f"no usable answer (finish: {resp.stop_reason}, {len(text)} characters)"
        return text, got

    def _log(self, rec: dict, text: str) -> None:
        self.calls_file.parent.mkdir(parents=True, exist_ok=True)
        with self.calls_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({**rec, "response": text}, ensure_ascii=False) + "\n")

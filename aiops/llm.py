"""Thin wrapper around the Claude API for the support prompts (week 11).

Everything that leaves the building goes through `ask()`:
  1. redact the inputs (aiops/redact.py)
  2. build the request: a stable system prompt marked for prompt caching, the rendered template,
     and a JSON schema when the prompt wants structured output
  3. dry run by default: return the exact request instead of sending it
  4. live (`live=True`, credentials from `ant auth login` or ANTHROPIC_API_KEY): send it, check
     stop_reason, parse and validate JSON, return text + token usage

Model: claude-opus-5-5 by default (override with AIOPS_MODEL). Requests opt into server-side
refusal fallbacks (fallbacks="default"): if the model declines, the API retries on a fallback
model inside the same call instead of failing the request.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

try:  # works both as `aiops.llm` and as a script-side import
    from redact import redact
except ImportError:  # pragma: no cover
    from aiops.redact import redact

MODEL = os.environ.get("AIOPS_MODEL", "claude-opus-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    pass


@dataclass
class Result:
    text: str
    data: dict | None = None
    request: dict = field(default_factory=dict)
    redactions: dict[str, int] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    dry_run: bool = True
    model: str = MODEL


def build_request(system: str, user: str, *, schema: dict | None, effort: str, max_tokens: int) -> dict:
    output_config: dict = {"effort": effort}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    return {
        "model": MODEL,
        "max_tokens": max_tokens,
        # The system prompt is identical on every call of one prompt type, so it is cached:
        # later calls read it at a fraction of the input price. Variable data stays in `messages`.
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": user}],
        "output_config": output_config,
    }


def validate(data: object, schema: dict, path: str = "$") -> list[str]:
    """Small JSON-schema subset check (type, required, enum, items). The API already enforces the
    schema with structured outputs; this catches drift if someone switches that off."""
    errors: list[str] = []
    t = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}
    if t in types and not isinstance(data, types[t]):
        return [f"{path}: expected {t}"]
    if "enum" in schema and data not in schema["enum"]:
        errors.append(f"{path}: {data!r} not in {schema['enum']}")
    if t == "object":
        for key in schema.get("required", []):
            if key not in data:
                errors.append(f"{path}.{key}: missing")
        for key, sub in schema.get("properties", {}).items():
            if key in data:
                errors += validate(data[key], sub, f"{path}.{key}")
    if t == "array" and "items" in schema:
        for i, item in enumerate(data):
            errors += validate(item, schema["items"], f"{path}[{i}]")
    return errors


def ask(system: str, user: str, *, schema: dict | None = None, effort: str = "medium",
        max_tokens: int = 16000, live: bool = False) -> Result:
    clean, counts = redact(user)
    request = build_request(system, clean, schema=schema, effort=effort, max_tokens=max_tokens)
    if not live:
        return Result(text="", request=request, redactions=counts, dry_run=True)

    import anthropic  # only needed live

    client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(**request, betas=[FALLBACK_BETA], fallbacks="default")
    except anthropic.RateLimitError as e:
        raise LLMError("rate limited after the SDK's retries; try again later") from e
    except anthropic.AuthenticationError as e:
        raise LLMError("no valid credentials: run `ant auth login` or set ANTHROPIC_API_KEY") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("could not reach the API (network / proxy)") from e

    if resp.stop_reason == "refusal":
        raise LLMError(f"the model declined: {getattr(resp.stop_details, 'category', None)}")
    if resp.stop_reason == "max_tokens":
        raise LLMError("output hit max_tokens; raise it or shorten the input")
    text = "".join(b.text for b in resp.content if b.type == "text")
    data = None
    if schema:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError(f"model returned invalid JSON: {e}") from e
        problems = validate(data, schema)
        if problems:
            raise LLMError("schema check failed: " + "; ".join(problems))
    u = resp.usage
    usage = {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
        "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
    }
    return Result(text=text, data=data, request=request, redactions=counts, usage=usage, dry_run=False,
                  model=resp.model)


def count_tokens(request: dict) -> int:
    """Input tokens a request would use (free endpoint, needs credentials). Use it to check a
    prompt fits and to estimate cost before running a batch."""
    import anthropic

    client = anthropic.Anthropic()
    r = client.messages.count_tokens(model=request["model"], system=request["system"], messages=request["messages"])
    return r.input_tokens

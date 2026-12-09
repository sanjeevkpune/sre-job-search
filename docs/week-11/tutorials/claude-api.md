# Calling an LLM from code: the Claude API

`aiops/llm.py` is about 150 lines. This walks through what each part does and why.

## Setup

```bash
pip install -r aiops/requirements.txt        # anthropic SDK (2.x) + PyYAML
ant auth login                               # browser sign-in to a Claude Console account; or:
export ANTHROPIC_API_KEY=...                 # an API key from the Console
```

The SDK finds credentials by itself (`anthropic.Anthropic()` with no arguments). Never put a key in
code or in the repo; in Kubernetes it would come from a Secret, in CI from the secret store.

## One request

```python
import anthropic

client = anthropic.Anthropic()
resp = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=16000,
    system="You are an SRE writing an incident summary ...",       # who the model is, the rules
    messages=[{"role": "user", "content": "<timeline>...</timeline>"}],  # the task and the data
    output_config={"effort": "medium"},                              # how hard to think
)
if resp.stop_reason == "refusal":   # always check why it stopped before reading the content
    ...
text = "".join(b.text for b in resp.content if b.type == "text")
```

- **model**: `claude-opus-5-5` is the default here (override with `AIOPS_MODEL`).
- **system** holds the stable instructions; **messages** holds this request's data.
- **effort** (`low`, `medium`, `high`, `xhigh`, `max`) trades depth of reasoning for tokens and time.
  Classification works at `low`; postmortem drafts and change reviews at `high`.
- **max_tokens** caps the output. Hitting it (`stop_reason == "max_tokens"`) means a cut-off answer.

## Structured output

When code reads the answer, ask for JSON that matches a schema and the API enforces it:

```python
output_config={
    "effort": "low",
    "format": {"type": "json_schema", "schema": {
        "type": "object", "additionalProperties": False,
        "required": ["category", "priority"],
        "properties": {
            "category": {"type": "string", "enum": ["refund-request", "checkout-failed", ...]},
            "priority": {"type": "string", "enum": ["P1", "P2", "P3", "P4"]},
        },
    }},
}
data = json.loads(text)
```

Every object needs `additionalProperties: false` and all properties `required`
(`promptlib.py check` enforces this for the library). Enums are also a security control: a
prompt-injected ticket still can only produce a real category.

## Prompt caching

```python
system=[{"type": "text", "text": LONG_STABLE_INSTRUCTIONS, "cache_control": {"type": "ephemeral"}}]
```

The cached prefix (everything up to the marker) is stored for a few minutes; later requests with
the same prefix read it at about a tenth of the input price and faster. Rules: put stable content
first and variable data after; any change in the prefix (a timestamp in the system prompt!)
invalidates it; prefixes below a minimum size (hundreds to a few thousand tokens depending on the
model) are not cached. Check `resp.usage.cache_read_input_tokens` to see it working. It pays off
when you include big stable context: the runbook library, the service catalogue.

## Refusals and fallbacks

Models can decline a request (`stop_reason == "refusal"`, with `stop_details.category`). Security
tooling text (exploit names in logs, for example) occasionally triggers this. `llm.py` opts into
server-side fallbacks: the API retries on a fallback model inside the same call.

```python
client.beta.messages.create(**request, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
```

## Errors

The SDK already retries rate limits and transient errors (2 retries by default). Catch specific
errors and turn them into messages an operator can act on: `AuthenticationError` (run
`ant auth login`), `RateLimitError` (try later), `APIStatusError` (status code and message),
`APIConnectionError` (network or proxy).

## Counting tokens

```python
client.messages.count_tokens(model=..., system=..., messages=...).input_tokens
```

Use it to check that 5,000 log lines fit, and to estimate a batch's cost before running it.

## Dry run by default

Every tool in `aiops/` prints the exact request (after redaction) unless you pass `--live`.
It's how you review what would leave your network, and it keeps CI free of API calls.

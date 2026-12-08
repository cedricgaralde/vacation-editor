"""Claude through the Anthropic API with the user's own key (ANTHROPIC_API_KEY): the app's alternative to the
Claude Code CLI. Replies are constrained to a JSON schema (structured outputs), streamed (plans are long), and
every call's token use is logged to analysis/claude_usage.jsonl so a Run knows what it cost.
"""
import base64, json, os, time
from pathlib import Path

VISION_MODEL = os.environ.get("VLOG_VISION_MODEL", "claude-sonnet-5-5")   # many images: cost matters most here
PLAN_MODEL = os.environ.get("VLOG_PLAN_MODEL", "claude-opus-5-5")         # one call where quality matters most
# $ per million tokens: input, output (prompt-cache reads are cheaper; ignored here, so estimates run high)
PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0), "claude-haiku-5-5": (0.1, 0.5),
          "claude-fable-5-2": (8.0, 40.0)}


def client():
    import anthropic
    return anthropic.Anthropic(max_retries=4)        # retries rate limits / overloads with backoff


def image_block(path):
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.standard_b64encode(Path(path).read_bytes()).decode()}}


def call_json(model, messages, schema, max_tokens=32000, label=""):
    """one request whose reply is JSON matching `schema`; returns (parsed, reply_text)"""
    with client().messages.stream(model=model, max_tokens=max_tokens, messages=messages,
                                  output_config={"format": {"type": "json_schema", "schema": schema}}) as s:
        msg = s.get_final_message()
    log_usage(model, msg.usage, label)
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError(f"the reply was cut off at {max_tokens} tokens")
    text = next(b.text for b in msg.content if b.type == "text")
    return json.loads(text), text


def log_usage(model, u, label):
    run = os.environ.get("VLOG_RUN")
    if not run:
        return
    rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": model, "label": label,
           "input": u.input_tokens, "output": u.output_tokens,
           "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
           "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
    pi, po = PRICES.get(model, (4.0, 20.0))
    rec["usd"] = round((rec["input"] + rec["cache_write"] * 1.25 + rec["cache_read"] * 0.1) * pi / 1e6
                       + rec["output"] * po / 1e6, 4)
    with open(Path(run) / "analysis" / "claude_usage.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")


def spent(run_dir):
    f = Path(run_dir) / "analysis" / "claude_usage.jsonl"
    if not f.exists():
        return 0.0
    return round(sum(json.loads(l)["usd"] for l in f.read_text().splitlines() if l.strip()), 2)


def estimate(n_clips, vision_done=0, plan=True):
    """rough Claude cost (US$) of a Run before it starts, from the clip count alone: (low, high)"""
    todo = max(0, n_clips - vision_done)
    vi, vo = PRICES.get(VISION_MODEL, (2.0, 10.0))
    pi, po = PRICES.get(PLAN_MODEL, (4.0, 20.0))
    # vision: ~1.1 contact sheets of ~1,300 tokens + ~250 tokens of text per clip in; ~600 tokens out (incl. thinking)
    vision = todo * ((1.1 * 1300 + 250) * vi + 600 * vo) / 1e6
    # plan: ~400 tokens of analysis per clip + 4k of brief in; ~25k out (plan + thinking); up to 2 fix rounds
    one = ((n_clips * 400 + 4000) * pi + 25000 * po) / 1e6 if plan else 0
    return round(vision + one, 2), round(vision * 1.5 + one * 2.5, 2)

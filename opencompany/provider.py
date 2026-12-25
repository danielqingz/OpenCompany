"""Model platforms, list prices and HTTP adapters. Pure text: no tools or retries."""
from dataclasses import asdict, dataclass, replace
import json
import os
import re
import urllib.error
import urllib.request


@dataclass(frozen=True)
class Tier:
    model: str
    input_rate: int  # hundredths of a microdollar per token = USD per 1M tokens × 100
    output_rate: int
    salary: int  # total input + output ceiling per task
    output: int
    tools: bool = False  # may search the web and run code in the platform's sandbox


# Output includes any reasoning tokens. Reasoning models can spend most of a small output budget
# before writing the JSON answer, so the shipped default leaves real room for both. Operators can
# override both numbers (or set either to unlimited) in Advanced settings. None means unlimited.
LIMITS = {"standard": (48000, 16000), "senior": (96000, 32000)}
MIN_TOKENS, MAX_TOKENS = 64, 2_000_000
# Reservations must stay finite even when an operator removes a hard cap.
FALLBACK_INPUT = LIMITS["standard"][0] - LIMITS["standard"][1]
FALLBACK_OUTPUT = LIMITS["standard"][1]
# Anthropic's Messages API requires a numeric max_tokens even when the operator sets no limit.
ANTHROPIC_UNLIMITED = 64000


def token_setting(value, label):
    """Parse one advanced limit: None means the shipped default, 'unlimited' means no cap."""
    if value is None or value == "":
        return None
    if value == "unlimited":
        return "unlimited"
    if isinstance(value, bool):
        raise ValueError("{}须为整数，或设为无上限".format(label))
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,7}", value):
        value = int(value)
    if type(value) is not int or not MIN_TOKENS <= value <= MAX_TOKENS:
        raise ValueError("{}须为 {}–{} 的整数，或设为无上限".format(label, MIN_TOKENS, MAX_TOKENS))
    return value


def token_limits(values):
    """Validate the operator's token limit settings, using None for each default."""
    if not isinstance(values, dict) or values.keys() - {"total", "output"}:
        raise ValueError("无效的额度设置")
    total = token_setting(values.get("total"), "最大总 tokens")
    output = token_setting(values.get("output"), "最大输出 tokens")
    if isinstance(total, int) and isinstance(output, int) and output > total:
        raise ValueError("最大输出 tokens 不能超过最大总 tokens")
    return dict(total=total, output=output)


def reserve_tokens(tier):
    """Tokens assumed for a task's cost reservation. Unlimited limits fall back to a soft estimate."""
    if tier.salary is None:
        return FALLBACK_INPUT, FALLBACK_OUTPUT if tier.output is None else tier.output
    if tier.output is None:
        return 0, tier.salary  # The finite total cap still bounds the bill; all of it could be output.
    return tier.salary - tier.output, tier.output


def input_room(tier, overhead=0):
    """Input tokens accepted before dispatch; None when the total limit is unlimited."""
    if tier.salary is None:
        return None
    return max(0, tier.salary - (tier.output or 0) - overhead)

# Standard pay-as-you-go USD list prices per 1M tokens (input, output), read from each
# pricing page on 2026-12-15. No cache, batch or regional adjustments. Check before use.
PLATFORMS = {
    "openai": dict(
        name="OpenAI", api="openai", base_url="https://api.openai.com/v1",
        pricing="https://developers.openai.com/api/docs/pricing",
        # First two entries remain the implicit standard/senior pair for old clients.
        # Additional Responses models, standard short-context prices checked 2026-12-19.
        models=(("gpt-5.4-mini", "0.75", "4.50"), ("gpt-5.4", "2.50", "15"),
                ("gpt-6-luna", "0.10", "0.50"), ("gpt-6.1-terra", "1", "5"),
                ("gpt-6.2-sol", "2", "10"), ("gpt-6.3-astra", "8", "40"),
                ("gpt-5.5", "5", "30"))),
    "anthropic": dict(
        name="Anthropic", api="anthropic", base_url="https://api.anthropic.com/v1",
        pricing="https://platform.claude.com/docs/en/about-claude/pricing",
        # The first two stay the implicit pair. Prices of the later entries checked 2026-12-22.
        models=(("claude-haiku-5-5", "0.10", "0.50"), ("claude-opus-5-5", "4", "20"),
                ("claude-sonnet-5-6", "2", "10"), ("claude-opus-5-6", "4", "20"),
                ("claude-fable-5-2", "8", "40"))),
    # Flash is $0.75 / $3.75 until 2026-12-31; the 2027 price is used so spend is never understated.
    "gemini": dict(
        name="Google Gemini", api="chat", base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        pricing="https://ai.google.dev/gemini-api/docs/pricing",
        models=(("gemini-3.8-flash", "1.50", "7.50"), ("gemini-3.1-pro-preview", "2", "12"))),
    # Peak-hour prices. Off-peak is half.
    "deepseek": dict(
        name="DeepSeek", api="chat", base_url="https://api.deepseek.com",
        pricing="https://api-docs.deepseek.com/quick_start/pricing",
        models=(("deepseek-flash", "0.30", "1.20"), ("deepseek-v4-pro", "1.32", "3.96"))),
    "xai": dict(
        name="xAI Grok", api="chat", base_url="https://api.x.ai/v1",
        pricing="https://docs.x.ai/docs/models",
        models=(("grok-4.20-0309-non-reasoning", "1.25", "2.50"), ("grok-4.7", "2", "6"))),
    "mistral": dict(
        name="Mistral", api="chat", base_url="https://api.mistral.ai/v1",
        pricing="https://docs.mistral.ai/inference/pricing",
        models=(("mistral-small-latest", "0.15", "0.60"), ("mistral-large-latest", "0.70", "2.10"))),
    "qwen": dict(
        name="阿里云百炼 Qwen", api="chat", base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        pricing="https://www.alibabacloud.com/help/en/model-studio/model-pricing",
        models=(("qwen3.8-flash", "0.15", "0.47"), ("qwen4-max", "1.50", "4.50"))),
    "zai": dict(
        name="智谱 Z.ai", api="chat", base_url="https://api.z.ai/api/paas/v4",
        pricing="https://docs.z.ai/guides/overview/pricing",
        models=(("glm-5.3-flash", "0.15", "0.50"), ("glm-5.4", "1.40", "4.40"))),
    "groq": dict(
        name="Groq", api="chat", base_url="https://api.groq.com/openai/v1",
        pricing="https://console.groq.com/docs/models",
        models=(("openai/gpt-oss-20b", "0.17", "0.36"), ("openai/gpt-oss-120b", "0.33", "0.71"))),
    # The platforms below take the model and its price from the operator.
    "openrouter": dict(
        name="OpenRouter", api="chat", base_url="https://openrouter.ai/api/v1",
        pricing="https://openrouter.ai/models"),
    "ollama": dict(name="Ollama（本机）", api="chat", base_url="http://localhost:11434/v1"),
    "custom": dict(name="自定义（OpenAI 兼容）", api="chat"),
}


# Where each platform's own SDK looks for a key. A key found here is only ever sent to that
# platform's fixed address, so the self-hosted "custom" entry deliberately has none.
KEY_ENV = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY",
           "deepseek": "DEEPSEEK_API_KEY", "xai": "XAI_API_KEY", "mistral": "MISTRAL_API_KEY",
           "qwen": "DASHSCOPE_API_KEY", "zai": "ZAI_API_KEY", "groq": "GROQ_API_KEY",
           "openrouter": "OPENROUTER_API_KEY"}


def env_key(platform):
    """The key exported in the shell that started the server, or an empty string."""
    return os.environ.get(KEY_ENV.get(platform, ""), "").strip()


def rate(price):
    if not isinstance(price, str) or not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,2})?", price):
        raise ValueError("请输入每百万 tokens 的美元价格，最多两位小数")
    dollars, _, cents = price.partition(".")
    return int(dollars) * 100 + int(cents.ljust(2, "0"))


def tiers(models):
    return {name: Tier(model, rate(i), rate(o), *LIMITS[name])
            for name, (model, i, o) in zip(LIMITS, models)}


TIERS = tiers(PLATFORMS["openai"]["models"])


MODEL_ID = r"[A-Za-z0-9._:/@-]{1,120}"


def connection(id_, platform="openai", base_url=None, model=None, input_price=None, output_price=None):
    """One API account as stored with a project. Never contains the key."""
    if not isinstance(platform, str) or platform not in PLATFORMS:
        raise ValueError("未知平台")
    p = PLATFORMS[platform]
    models = p.get("models")
    selected = bool(models and model is not None)
    if selected:
        match = next((item for item in models if item[0] == model), None)
        if not match:
            # A model newer than this list is fine as long as the operator states its price.
            if input_price is None or output_price is None:
                raise ValueError("模型不属于所选平台")
            if not isinstance(model, str) or not re.fullmatch(MODEL_ID, model):
                raise ValueError("请填写模型 ID")
            match = (model, input_price, output_price)
        # Both task sizes use the selected model's own rates.
        models = (match, match)
    if not models:
        if not isinstance(model, str) or not re.fullmatch(MODEL_ID, model):
            raise ValueError("请填写模型 ID")
        free = platform == "ollama"
        models = ((model, "0" if free else input_price, "0" if free else output_price),) * 2
    url = p.get("base_url")
    if not url:
        if not isinstance(base_url, str) or not re.fullmatch(
                r"(https://[A-Za-z0-9.-]+|http://(localhost|127\.0\.0\.1))(:[0-9]{1,5})?(/[A-Za-z0-9._/-]*)?",
                base_url) or len(base_url) > 200:
            raise ValueError("接口地址须为 https，或本机的 http 地址")
        url = base_url.rstrip("/")
    return dict(id=id_, platform=platform, fixed=selected or not p.get("models"), name=p["name"], api=p["api"], base_url=url,
                pricing=p.get("pricing"), keyless=url.startswith("http://"),
                tiers={k: asdict(v) for k, v in tiers(models).items()})


# Server-side tools run on the platform, never on this machine. Search results and tool output come
# back as input tokens, so a task with tools gets extra room, and tool calls carry their own fees.
TOOL_ROOM = 60000
# Microdollars. OpenAI: web search $10–25 per 1k calls (the higher is used) and $0.03 per sandbox
# session. Anthropic: web search $10 per 1k, code execution free alongside the web tools.
# Sources: developers.openai.com/api/docs/pricing, platform.claude.com/docs/en/about-claude/pricing
TOOL_FEES = {"openai": dict(search=25_000, sandbox=30_000, calls=3),
             "anthropic": dict(search=10_000, sandbox=0, calls=3)}


def with_tools(tier, api):
    if api not in TOOL_FEES:
        return tier
    salary = None if tier.salary is None else tier.salary + TOOL_ROOM
    return replace(tier, salary=salary, tools=True)


def tool_reserve(api):
    fees = TOOL_FEES[api]
    return fees["search"] * fees["calls"] + fees["sandbox"]


def last_json(texts):
    """With tools a reply has commentary between tool calls. The answer is the last block that parses."""
    for text in [*reversed(texts), "\n".join(texts)]:
        try:
            value = parse(text)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def answer(texts):
    """The reply as the agreed JSON object. A model that wrote plain prose instead still did the
    work, so its text becomes the deliverable rather than a failed task. Returns (value, note)."""
    value = last_json(texts)
    if value is not None:
        return value, ""
    text = "\n".join(texts).strip()
    if not text:
        return None, "模型的回复是空的"
    return {"artifact": text}, "模型没有按约定的 JSON 格式回复，已把全文当作成果"


def cost(tier, inputs, outputs):
    return (tier.input_rate * inputs + tier.output_rate * outputs + 99) // 100


def usage_count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid token count")
    return value


class NoGeneration(Exception):
    """Generation was not dispatched, or the platform rejected the request. Carries the reason."""
    passing = False  # True when the same request is likely to work a little later.
    bad_key = False  # True when the platform did not accept the API key.


class Passing(NoGeneration):
    """Rate limits, an overloaded platform or no connection. Nothing was generated."""
    passing = True


TOO_LONG = "输入超过这位成员单项任务的上限"


def counted(call, room):
    """An exact input count before dispatch. Any failure here means nothing was generated."""
    try:
        count = usage_count(call()["input_tokens"])
    except NoGeneration:
        raise
    except Exception as error:
        reason = getattr(error, "reason", None) or type(error).__name__
        raise Passing(f"无法连接模型平台（{reason}）") from None
    if room is not None and count > room:
        raise NoGeneration(TOO_LONG)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse(text):
    """Models without a strict JSON mode often wrap the object in prose or a code fence."""
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1]) if 0 <= start < end else None


def estimate(text):
    """A deliberately high token estimate for platforms without a counting endpoint."""
    wide = sum(ord(c) > 127 for c in text)
    return wide * 3 // 2 + (len(text) - wide + 1) // 2 + 64


TOOL_OVERHEAD = 5000  # Roughly what the tool definitions add to every request that carries them.


def light(text):
    """A realistic estimate for platforms that count exactly before dispatch. Used only to decide
    how much handed-over work fits; the platform's own count still has the last word."""
    wide = sum(ord(c) > 127 for c in text)
    return wide * 6 // 5 + (len(text) - wide) * 3 // 10 + 64


def shorten(text, keep):
    """Keep the opening and the end of a long document, and say how much was left out."""
    if len(text) <= keep:
        return text
    target = keep
    while True:
        head, tail = target * 7 // 10, target * 3 // 10
        omitted = len(text) - head - tail
        out = f"{text[:head]}\n…（中间略去 {omitted} 字）…\n{text[len(text) - tail:]}"
        if len(out) < len(text) and len(out) <= keep:
            return out
        if target == 0:
            return out
        target = max(0, target - max(32, len(out) - keep))


def reasoning_tokens(usage):
    """Reasoning/thinking tokens are billed as output where the platform reports them separately."""
    for key, field in (("output_tokens_details", "reasoning_tokens"),
                       ("completion_tokens_details", "reasoning_tokens"),
                       ("output_tokens_details", "thinking_tokens")):
        detail = usage.get(key)
        if isinstance(detail, dict) and type(detail.get(field)) is int and detail[field] >= 0:
            return detail[field]
    return 0


class Adapter:
    def __init__(self, key, base_url):
        self.key, self.base_url = key, base_url
        self.note = ""  # Why the last reply could not be used as it came, if it could not.
        self.estimated = False  # The platform reported no usage, so the count is our own estimate.
        self.truncated = False  # The platform stopped because the output budget ran out.
        self.reasoning = 0  # Reasoning/thinking tokens included in the reported output, when known.

    def headers(self):
        return {"Authorization": "Bearer " + self.key} if self.key else {}

    def post(self, route, body):
        req = urllib.request.Request(self.base_url + route, json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **self.headers()})
        try:
            # CPU-only inference can legitimately take longer than a cloud round trip.
            # Keep this below the scheduler's five-minute watchdog.
            timeout = 240 if self.base_url.startswith("http://") else 90
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
                return json.loads(response.read(2_000_000))
        except urllib.error.HTTPError as error:
            # 503 and 529 mean the platform had no capacity to take the request. Other 5xx
            # answers may arrive after generation has started, so they stay unconfirmed.
            if error.code in (429, 503, 529):
                raise Passing(self.rejection(error)) from None
            if 400 <= error.code < 500:  # Rejected before any generation: key, model or request.
                rejected = NoGeneration(self.rejection(error))
                # Some platforms answer 400 or 403 for a wrong key, and say so in the message.
                rejected.bad_key = error.code == 401 or error.code in (400, 403) and bool(
                    re.search(r"api[ _-]?key", str(rejected), re.I))
                raise rejected from None
            raise

    def send(self, route, body):
        """Post, and if the platform names a top-level parameter it does not know, drop it and try again.
        A 400 means nothing was generated, so the retry costs nothing."""
        body = dict(body)
        for _ in range(3):
            try:
                return self.post(route, body)
            except NoGeneration as rejected:
                unknown = re.search(r"Unknown parameter: '([A-Za-z_]+)'", str(rejected))
                if not unknown or unknown[1] not in body or unknown[1] in ("model", "input", "messages"):
                    raise
                del body[unknown[1]]
        return self.post(route, body)

    def rejection(self, error):
        """The platform's own explanation, without anything that looks like a key."""
        try:
            detail = json.loads(error.read(4000))["error"]
            detail = detail["message"] if isinstance(detail, dict) else detail
        except Exception:
            detail = ""
        detail = str(detail).replace(self.key or "\0", "[密钥]")
        detail = re.sub(r"\b(sk|xai|gsk|AIza)[-\w*.]{6,}", "[密钥]", detail)[:240]
        return f"平台拒绝了请求（{error.code}）" + ("：" + detail if detail else "")


class OpenAI(Adapter):
    """Responses API, with an exact input count before dispatch."""
    def __init__(self, key, base_url=PLATFORMS["openai"]["base_url"]):
        super().__init__(key, base_url + "/responses")

    def __call__(self, tier, instructions, context):
        # JSON mode requires the word JSON in the input itself, not only in the instructions.
        self.truncated, self.reasoning = False, 0
        body = {"model": tier.model, "instructions": instructions, "input": "Context as JSON:\n" + context}
        extra = {}
        if tier.tools:  # JSON mode is left off with tools and the reply is parsed leniently instead.
            body["tools"] = [{"type": "web_search"}, {"type": "code_interpreter", "container": {"type": "auto"}}]
            extra["max_tool_calls"] = TOOL_FEES["openai"]["calls"]  # A generation setting. Counting rejects it.
        else:
            body["text"] = {"format": {"type": "json_object"}}
        counted(lambda: self.send("/input_tokens", body),
                input_room(tier, TOOL_ROOM if tier.tools else 0))
        request = dict(body, store=False, service_tier="default", reasoning={"effort": "low"}, **extra)
        if tier.output is not None:  # Unlimited leaves the ceiling to the platform's own model limit.
            request["max_output_tokens"] = tier.output
        if tier.tools:
            # Ask for JSON mode with tools as well. If the platform refuses the combination,
            # the refusal costs nothing and the request goes again without it.
            try:
                data = self.send("", dict(request, text={"format": {"type": "json_object"}}))
            except Passing:
                raise
            except NoGeneration:
                data = self.send("", request)
        else:
            data = self.send("", request)
        usage = data["usage"]
        i, o = usage_count(usage["input_tokens"]), usage_count(usage["output_tokens"])
        self.reasoning = reasoning_tokens(usage)
        value, fee = None, 0
        try:
            items = data["output"]
            if data.get("status") == "completed":
                value, self.note = answer([c["text"] for item in items if item.get("type") == "message"
                                           for c in item.get("content", []) if c.get("type") == "output_text"])
            else:
                why = (data.get("incomplete_details") or {}).get("reason") or data.get("status")
                self.truncated = why in ("max_output_tokens", "max_tokens", "length")
                self.note = f"平台没有给出完整回复（{why}）"
            kinds = [item.get("type") for item in items]
            fee = (TOOL_FEES["openai"]["search"] * kinds.count("web_search_call")
                   + TOOL_FEES["openai"]["sandbox"] * ("code_interpreter_call" in kinds))
        except (KeyError, TypeError, AttributeError):
            pass
        return value, i, o, fee


class Anthropic(Adapter):
    """Messages API over plain HTTP, keeping the project free of third-party packages."""
    def headers(self):
        return {"x-api-key": self.key, "anthropic-version": "2026-10-21"}

    def __call__(self, tier, instructions, context):
        self.truncated, self.reasoning = False, 0
        messages = [{"role": "user", "content": context}]
        body = {"model": tier.model, "system": instructions, "messages": messages}
        if tier.tools:
            calls = TOOL_FEES["anthropic"]["calls"]
            body["tools"] = [{"type": "web_search_20260318", "name": "web_search", "max_uses": calls},
                             {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": calls,
                              "max_content_tokens": 6000},
                             {"type": "code_execution_20260521", "name": "code_execution"}]
        counted(lambda: self.post("/messages/count_tokens", body),
                input_room(tier, 64 + (TOOL_ROOM if tier.tools else 0)))
        # Thinking cannot be switched off on current models and is billed as output.
        if tier.output is not None:
            max_tokens = tier.output
        elif tier.salary is not None:
            max_tokens = min(tier.salary, ANTHROPIC_UNLIMITED)
        else:
            max_tokens = ANTHROPIC_UNLIMITED
        body.update(max_tokens=max_tokens, output_config={"effort": "low"})
        i = o = searches = 0
        for _ in range(4):  # The platform may pause a long tool loop. Resume it a few times at most.
            try:
                data = self.post("/messages", body)
            except NoGeneration as rejected:
                if not o:
                    raise
                # Earlier rounds of this reply were billed. Never report them as free.
                raise RuntimeError(str(rejected)) from None
            usage = data["usage"]
            i += sum(usage_count(usage.get(k) or 0) for k in
                     ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            o += usage_count(usage["output_tokens"])
            self.reasoning += reasoning_tokens(usage)
            searches += usage_count((usage.get("server_tool_use") or {}).get("web_search_requests") or 0)
            if data.get("stop_reason") != "pause_turn":
                break
            messages.append({"role": "assistant", "content": data["content"]})
            if (data.get("container") or {}).get("id"):
                body["container"] = data["container"]["id"]
        value = None
        if data.get("stop_reason") == "end_turn":
            try:
                value, self.note = answer([b["text"] for b in data["content"] if b.get("type") == "text"])
            except (KeyError, TypeError):
                pass
        else:
            self.truncated = data.get("stop_reason") == "max_tokens"
            self.note = f'平台没有给出完整回复（{data.get("stop_reason")}）'
        return value, i, o, TOOL_FEES["anthropic"]["search"] * searches


class Chat(Adapter):
    """OpenAI-compatible Chat Completions, the format most platforms and local servers accept."""
    def __call__(self, tier, instructions, context):
        self.truncated, self.reasoning = False, 0
        room = input_room(tier)
        if room is not None and estimate(instructions + context) > room:
            raise NoGeneration(TOO_LONG)
        body = {"model": tier.model, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": instructions},
                             {"role": "user", "content": context}]}
        if tier.output is not None:
            body["max_tokens"] = tier.output
        data = self.post("/chat/completions", body)
        usage = data.get("usage") or {}
        self.reasoning = reasoning_tokens(usage)
        try:
            i, o = usage_count(usage["prompt_tokens"]), usage_count(usage["completion_tokens"])
        except (KeyError, TypeError, ValueError):
            # Some compatible servers leave usage out. Keep the work and count on the high side,
            # within the ceiling this task reserved.
            text = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            guess = estimate(text)
            i, o = estimate(instructions + context), min(tier.output, guess) if tier.output is not None else guess
            self.estimated = True
        value = None
        try:
            choice = data["choices"][0]
            if choice.get("finish_reason") == "stop":
                value, self.note = answer([choice["message"]["content"]])
            else:
                self.truncated = choice.get("finish_reason") == "length"
                self.note = f'平台没有给出完整回复（{choice.get("finish_reason")}）'
        except (KeyError, IndexError, TypeError, ValueError):
            pass
        return value, i, o


def connect(key, conn):
    return {"openai": OpenAI, "anthropic": Anthropic, "chat": Chat}[conn["api"]](key, conn["base_url"])


def catalog():
    """What the launch form shows: names, default models, list prices and their source."""
    return {k: dict(name=p["name"], pricing=p.get("pricing"), needs_url="base_url" not in p,
                    needs_model="models" not in p, free=k == "ollama",
                    env=KEY_ENV[k] if env_key(k) else "",  # The name only. The key never leaves the server.
                    models=[dict(model=m, input=i, output=o) for m, i, o in p.get("models", ())])
            for k, p in PLATFORMS.items()}

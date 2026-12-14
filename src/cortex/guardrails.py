'''
    The guardrail layer. check_input runs before the agent is invoked, so a blocked message never reaches the LLM or any tool.
    Tool-call and output guardrails come later, once approvals and the API exist.
'''
import math
import re
import uuid
from collections import Counter

from detect_secrets.core.scan import scan_line
from detect_secrets.settings import configure_settings_from_baseline

from cortex.llm_utils import client
from cortex.logger import setup_logger

logger = setup_logger('guardrails')

MAX_INPUT_CHARS = 4000

# a random marker placed in the system prompt; a reply that holds it is a prompt leak. New per process.
CANARY = f"canary-{uuid.uuid4().hex[:12]}"

# our own short list stays as a backstop: detect-secrets matches the old OpenAI key format only
KNOWN_KEYS = re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36,}|xox[abp]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35}|eyJ[\w-]+\.[\w-]+\.[\w-]+")
LABELLED_SECRET = re.compile(r"(?i)\b(?:api[_-]?key|secret|token|passw(?:or)?d|bearer|authorization)\b[\s:=\"']+([^\s\"']{8,})")
# no "/", "-" or "_": they split note paths, slugs and file names (Expense_and_Meal_Reimbursement_v4.pdf) into short words; dashed provider keys are caught by KNOWN_KEYS
# shortcut: a random key with "_" is split into pieces and only a piece of 24+ chars is caught; upgrade by scoring _-separated words against a dictionary
# a whole URL is matched first and left alone: article ids in paths look random (cricket.../i1uggk4wavlw7oa0yu5s4y8k); key=value in a URL is still caught by LABELLED_SECRET
TOKEN_LIKE = re.compile(r"https?://\S+|[A-Za-z0-9+=]{24,}")


# detect-secrets' format detectors. Its entropy and keyword detectors only look at quoted strings in code, so they are left out: the label and entropy layers below are ours.
DETECTORS = {"plugins_used": [{"name": n + "Detector"} for n in (
    "Artifactory", "AWSKey", "AzureStorageKey", "BasicAuth", "Cloudant", "DiscordBotToken", "GitHubToken", "GitLabToken",
    "IbmCloudIam", "IbmCosHmac", "JwtToken", "Mailchimp", "Npm", "OpenAI", "PrivateKey", "PypiToken", "SendGrid",
    "Slack", "Softlayer", "SquareOAuth", "Stripe", "TelegramBotToken", "TwilioKey")]}


# set once, at import: the list never changes, so there is nothing to set and restore per call (transient_settings does that,
# and it also clears the library's caches every time, so concurrent request threads could scan with the wrong settings)
configure_settings_from_baseline(DETECTORS)


def _library_hits(text: str) -> list[tuple[str, str]]:
    '''
        (secret type, matched value) for every format detect-secrets knows. It scans one line at a time.
    '''
    return [(s.type, s.secret_value) for line in text.splitlines() for s in scan_line(line)]


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


REDACTED = "[REDACTED]"


def redact(text: str) -> str:
    '''
        Replaces anything that looks like a credential with [REDACTED]: a known key format, the value after a
        secret-like label, or a long random-looking token. The rest of the text is kept.
    '''
    # a detector may return only part of the key (GitHub: just "ghp"), so the whole space-delimited word around the hit goes
    for _, value in _library_hits(text):
        text = re.sub(r"\S*" + re.escape(value) + r"\S*", REDACTED, text)
    text = KNOWN_KEYS.sub(REDACTED, text)
    text = LABELLED_SECRET.sub(lambda m: m.group(0).replace(m.group(1), REDACTED), text)
    # shortcut: 4.0 bits/char is a guess that flags random keys, not words; tune on your own false positives
    # a digit is required: note paths like study/rag/chunking-strategies are long and varied but hold no digits
    return TOKEN_LIKE.sub(lambda m: REDACTED if _random_looking(m.group(0)) else m.group(0), text)


def _random_looking(token: str) -> bool:
    return not token.startswith("http") and bool(re.search(r"\d", token)) and _entropy(token) > 4.0


def has_secret(text: str) -> bool:
    '''
        True if the text looks like it holds a credential. See redact for what counts.
    '''
    return redact(text) != text


def secret_hits(text: str) -> list[str]:
    '''
        What redact would remove and which rule caught it, for the log. Only the first 4 characters and the length
        of each hit are shown, because the log must not become a second place where secrets are stored.
    '''
    mask = lambda s: f"{s[:4]}... ({len(s)} chars)"
    return ([f"detect-secrets {kind}: {mask(value)}" for kind, value in _library_hits(text)]
            + [f"known key format: {mask(m.group(0))}" for m in KNOWN_KEYS.finditer(text)]
            + [f"value after label '{m.group(0)[:m.start(1) - m.start(0)].strip(' :=\"')}': {mask(m.group(1))}" for m in LABELLED_SECRET.finditer(text)]
            + [f"random-looking token: {mask(m.group(0))}, entropy {_entropy(m.group(0)):.1f}" for m in TOKEN_LIKE.finditer(text) if _random_looking(m.group(0))])


def check_input(text: str) -> str | None:
    '''
        Returns why the message is blocked, or None when it may go to the agent.
        Rules first (empty, too long, secrets), then OpenAI's moderation endpoint (free) for harmful content.
    '''
    if not text.strip():
        return "Empty message."
    if len(text) > MAX_INPUT_CHARS:
        return f"Message too long ({len(text)} chars, limit {MAX_INPUT_CHARS})."
    if has_secret(text):
        logger.info(f"Blocked input, looks like a secret: {secret_hits(text)}")
        return "Message looks like it contains a secret or API key. Remove it and try again."
    try:
        result = client.moderations.create(model="omni-moderation-latest", input=text).results[0]
    except Exception as e:
        # fails closed: if the check cannot run, nothing goes to the agent
        logger.error(f"Moderation call failed: {e}")
        return "Could not check the message, try again."
    if result.flagged:
        flagged = [name for name, hit in result.categories.model_dump().items() if hit]
        logger.info(f"Blocked input, categories: {flagged}")
        return f"Message blocked by content policy ({', '.join(flagged)})."
    return None


def check_output(text: str, system_prompt: str) -> str | None:
    '''
        Returns why a reply must not be shown, or None. Catches the canary, a verbatim line of the system prompt,
        and anything that looks like a secret. Paraphrased or translated prompt text gets through.
    '''
    if CANARY in text or any(len(line.strip()) >= 40 and line.strip() in text for line in system_prompt.splitlines()):
        logger.warning("Blocked reply: system prompt leak")
        return "system prompt leak"
    if has_secret(text):
        logger.warning(f"Blocked reply: looks like a secret: {secret_hits(text)}")
        return "possible secret"
    return None

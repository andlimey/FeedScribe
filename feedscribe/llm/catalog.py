"""Check configured OpenRouter models against OpenRouter's public model catalog.

The catalog is untrusted remote input: every field is validated before use, and any
failure to fetch or parse it makes `fetch_catalog` return None so callers can fail open.
"""

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum

CATALOG_URL = "https://openrouter.ai/api/v1/models"
_ALLOWED_URL_PREFIX = "https://openrouter.ai/"
TIMEOUT_SECONDS = 10
MAX_CATALOG_BYTES = 8 * 1024 * 1024
MIN_CATALOG_ENTRIES = 50

_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ][\d:.+\-Z]*)?")


class ModelStatus(str, Enum):
    OK = "ok"
    MISSING = "missing"
    EXPIRING = "expiring"
    NO_LONGER_FREE = "no-longer-free"


@dataclass(frozen=True)
class ModelCheck:
    model_id: str
    status: ModelStatus
    expiration_date: str | None = None


@dataclass(frozen=True)
class CatalogReport:
    checks: list[ModelCheck]

    @property
    def usable(self) -> list[str]:
        return [c.model_id for c in self.checks if c.status is not ModelStatus.MISSING]

    @property
    def problems(self) -> list[ModelCheck]:
        return [c for c in self.checks if c.status is not ModelStatus.OK]


def _valid_expiration(value: object) -> str | None:
    if isinstance(value, str) and _ISO_DATE_RE.fullmatch(value):
        return value
    return None


def _charges(pricing: object) -> bool:
    if not isinstance(pricing, dict):
        return False
    for key in ("prompt", "completion"):
        try:
            if Decimal(str(pricing.get(key))) != 0:
                return True
        except (InvalidOperation, ValueError):
            continue
    return False


def _classify_one(model_id: str, entry: dict | None) -> ModelCheck:
    if entry is None:
        return ModelCheck(model_id, ModelStatus.MISSING)
    expiration = _valid_expiration(entry.get("expiration_date"))
    if expiration:
        return ModelCheck(model_id, ModelStatus.EXPIRING, expiration)
    if model_id.endswith(":free") and _charges(entry.get("pricing")):
        return ModelCheck(model_id, ModelStatus.NO_LONGER_FREE)
    return ModelCheck(model_id, ModelStatus.OK)


def classify(configured: list[str], catalog: list[dict]) -> CatalogReport:
    by_id = {e["id"]: e for e in catalog if isinstance(e, dict) and isinstance(e.get("id"), str)}
    return CatalogReport([_classify_one(m, by_id.get(m)) for m in configured])


def describe(check: ModelCheck) -> str:
    if check.status is ModelStatus.MISSING:
        return (
            f"Model {check.model_id} no longer exists on OpenRouter and was skipped. "
            "Replace it in llm.models in config.yaml."
        )
    if check.status is ModelStatus.EXPIRING:
        return (
            f"Model {check.model_id} is scheduled to be retired by OpenRouter on "
            f"{check.expiration_date}. Pick a replacement in llm.models in config.yaml."
        )
    if check.status is ModelStatus.NO_LONGER_FREE:
        return (
            f"Model {check.model_id} is listed as free but OpenRouter now charges for it. "
            "Replace it in llm.models in config.yaml if you want to stay on the free tier."
        )
    return f"Model {check.model_id} is available."


def fetch_catalog() -> list[dict] | None:
    """Fetch the public model catalog, or return None if it can't be fetched or trusted.

    No credentials are sent: the endpoint is public, and the URL is a fixed constant.
    """
    request = urllib.request.Request(
        CATALOG_URL,
        headers={"Accept": "application/json", "User-Agent": "feedscribe-model-check"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            if not response.geturl().startswith(_ALLOWED_URL_PREFIX):
                return None
            body = response.read(MAX_CATALOG_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError):
        return None

    if len(body) > MAX_CATALOG_BYTES:
        return None
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return None

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        return None
    entries = [e for e in data if isinstance(e, dict) and isinstance(e.get("id"), str)]
    if len(entries) < MIN_CATALOG_ENTRIES:
        return None
    return entries

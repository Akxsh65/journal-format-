import json
from pathlib import Path

from app.models.schemas import ConferenceSchema

_SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"

_LOOKUP: dict[tuple[str, frozenset[str]], str] = {
    ("IEEEtran", frozenset({"10pt", "twocolumn", "conference"})): "ieee_tran_10pt.json",
    ("acmart", frozenset({"sigconf"})): "acm_sigconf.json",
    ("article", frozenset({"final"})): "neurips_2025.json",
}


def lookup_schema(doc_class: str, options: list[str]) -> ConferenceSchema | None:
    """Resolve a curated ConferenceSchema by document class and options."""
    filename = _LOOKUP.get((doc_class, frozenset(options)))
    if filename is None:
        return None
    path = _SCHEMAS_DIR / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    return ConferenceSchema.model_validate(data)

"""Site Ontology loader, bSDD trade resolver, concept search, and OntoFlow quality gate."""

from __future__ import annotations

import functools
import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"

_SPACE_PUNCT_RE = re.compile(r"[\s·•\-_/（）()【】\[\]]+")
_RUNTIME_LOCK = threading.Lock()
_RUNTIME_TRADE_OVERRIDES: dict[str, dict[str, Any]] = {}


def _norm_term(raw: str) -> str:
    return _SPACE_PUNCT_RE.sub("", (raw or "").strip().lower())


@dataclass(frozen=True)
class TradeEntry:
    """Standardized construction trade aligned with buildingSMART bSDD."""

    trade_id: str
    bsdd_uri: str
    national_code: str
    name_zh: str
    name_en: str
    aliases: tuple[str, ...]
    requires_special_cert: bool
    daily_wage_min: float
    daily_wage_max: float
    ambiguous_requires_review: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "trade_id": self.trade_id,
            "bsdd_uri": self.bsdd_uri,
            "national_code": self.national_code,
            "name_zh": self.name_zh,
            "name_en": self.name_en,
            "aliases": list(self.aliases),
            "requires_special_cert": self.requires_special_cert,
            "daily_wage_min": self.daily_wage_min,
            "daily_wage_max": self.daily_wage_max,
            "ambiguous_requires_review": self.ambiguous_requires_review,
        }


@functools.lru_cache(maxsize=1)
def load_ontology_doc() -> dict[str, Any]:
    path = _ASSETS_DIR / "dicon_aec_ontology.json"
    return json.loads(path.read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def load_trade_dictionary_doc() -> dict[str, Any]:
    path = _ASSETS_DIR / "bsdd_trade_dictionary.json"
    return json.loads(path.read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def load_shacl_shapes_doc() -> dict[str, Any]:
    path = _ASSETS_DIR / "shacl_shapes.json"
    return json.loads(path.read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def load_competency_questions_doc() -> dict[str, Any]:
    path = _ASSETS_DIR / "competency_questions.json"
    return json.loads(path.read_text(encoding="utf-8"))


def set_runtime_trade_overrides(certifications: list[dict[str, Any]]) -> int:
    """Hot-reload certified OntoStudio trade aliases & wage bounds into runtime lookup."""
    next_overrides: dict[str, dict[str, Any]] = {}
    for cert in certifications:
        if cert.get("cert_kind") == "trade_alias_override" and cert.get("status") == "certified":
            key = str(cert.get("target_key") or "").strip()
            if key:
                next_overrides[key] = dict(cert.get("payload") or {})
    with _RUNTIME_LOCK:
        _RUNTIME_TRADE_OVERRIDES.clear()
        _RUNTIME_TRADE_OVERRIDES.update(next_overrides)
        _trade_index.cache_clear()
    return len(next_overrides)


def clear_runtime_trade_overrides() -> None:
    """Clear runtime trade overrides (primarily for test isolation)."""
    with _RUNTIME_LOCK:
        _RUNTIME_TRADE_OVERRIDES.clear()
        _trade_index.cache_clear()


@functools.lru_cache(maxsize=1)
def _trade_index() -> tuple[tuple[TradeEntry, ...], dict[str, TradeEntry]]:
    doc = load_trade_dictionary_doc()
    overrides = dict(_RUNTIME_TRADE_OVERRIDES)
    entries: list[TradeEntry] = []
    lookup: dict[str, TradeEntry] = {}
    for item in doc.get("trades", []):
        tid = str(item["trade_id"])
        aliases = [str(a) for a in item.get("aliases", [])]
        w_min = float(item["daily_wage_min"])
        w_max = float(item["daily_wage_max"])
        ov = overrides.get(tid)
        if ov is not None:
            for extra in ov.get("extra_aliases") or []:
                s = str(extra).strip()
                if s and s not in aliases:
                    aliases.append(s)
            if ov.get("daily_wage_min") is not None:
                w_min = float(ov["daily_wage_min"])
            if ov.get("daily_wage_max") is not None:
                w_max = float(ov["daily_wage_max"])
        entry = TradeEntry(
            trade_id=tid,
            bsdd_uri=str(item["bsdd_uri"]),
            national_code=str(item["national_code"]),
            name_zh=str(item["name_zh"]),
            name_en=str(item["name_en"]),
            aliases=tuple(aliases),
            requires_special_cert=bool(item.get("requires_special_cert", False)),
            daily_wage_min=w_min,
            daily_wage_max=w_max,
            ambiguous_requires_review=bool(item.get("ambiguous_requires_review", False)),
        )
        entries.append(entry)
        for token in (entry.trade_id, entry.bsdd_uri, entry.name_zh, entry.name_en, *entry.aliases):
            key = _norm_term(token)
            if key:
                lookup[key] = entry
    return tuple(entries), lookup


def list_trades() -> tuple[TradeEntry, ...]:
    return _trade_index()[0]


def resolve_trade(raw_trade: str | None) -> TradeEntry | None:
    """Resolve a raw Chinese/English construction trade string or alias to bSDD TradeEntry."""
    key = _norm_term(raw_trade or "")
    if not key:
        return None
    entries, lookup = _trade_index()
    exact = lookup.get(key)
    if exact is not None:
        return exact
    # Substring fallback for composite labels like "劳务-外架工(特种)" -> 架子工.
    for entry in entries:
        if entry.ambiguous_requires_review:
            continue
        for cand in (entry.name_zh, *entry.aliases):
            ck = _norm_term(cand)
            if len(ck) >= 2 and (ck in key or key in ck):
                return entry
    return None


def resolve_concepts(
    query: str = "",
    *,
    domain: str = "",
    limit: int = 8,
) -> dict[str, Any]:
    """Ground a natural-language construction query against Ontology classes, metrics, trades & CQs."""
    onto = load_ontology_doc()
    cqs_doc = load_competency_questions_doc()
    needle = _norm_term(query)
    raw_terms = [t.strip().lower() for t in re.split(r"[\s,，、/]+", query or "") if t.strip()]

    def _matches(blobs: list[str]) -> int:
        if not needle:
            return 1
        score = 0
        joined = " ".join(blobs).lower()
        norm_joined = _norm_term(joined)
        if needle in norm_joined:
            score += 5
        for term in raw_terms:
            nt = _norm_term(term)
            if nt and nt in norm_joined:
                score += 3
        # Character bigram overlap for Chinese compound queries.
        if len(needle) >= 2:
            for idx in range(len(needle) - 1):
                bg = needle[idx : idx + 2]
                if bg in norm_joined:
                    score += 1
        return score

    scored_classes: list[tuple[int, dict[str, Any]]] = []
    for cls in onto.get("classes", []):
        blobs = [
            str(cls.get("id", "")),
            str(cls.get("label_zh", "")),
            str(cls.get("label_en", "")),
            str(cls.get("definition_zh", "")),
            " ".join(str(s) for s in cls.get("synonyms", [])),
        ]
        sc = _matches(blobs)
        if sc > 0:
            scored_classes.append((sc, cls))
    scored_classes.sort(key=lambda pair: pair[0], reverse=True)

    scored_metrics: list[tuple[int, dict[str, Any]]] = []
    for metric in onto.get("certified_metrics", []):
        blobs = [
            str(metric.get("id", "")),
            str(metric.get("label_zh", "")),
            str(metric.get("formula_spec", "")),
            " ".join(str(r) for r in metric.get("anti_hallucination_rules", [])),
        ]
        sc = _matches(blobs)
        if sc > 0 or not needle:
            scored_metrics.append((sc, metric))
    scored_metrics.sort(key=lambda pair: pair[0], reverse=True)

    scored_cqs: list[tuple[int, dict[str, Any]]] = []
    clean_domain = (domain or "").strip().lower()
    for cq in cqs_doc.get("questions", []):
        if clean_domain and str(cq.get("domain", "")).lower() != clean_domain:
            continue
        blobs = [
            str(cq.get("cq_id", "")),
            str(cq.get("domain", "")),
            str(cq.get("question_zh", "")),
            " ".join(str(c) for c in cq.get("target_classes", [])),
        ]
        sc = _matches(blobs)
        if sc > 0:
            scored_cqs.append((sc, cq))
    scored_cqs.sort(key=lambda pair: pair[0], reverse=True)

    matched_trades: list[dict[str, Any]] = []
    direct_trade = resolve_trade(query) if needle else None
    if direct_trade is not None:
        matched_trades.append(direct_trade.to_dict())
    else:
        for entry in list_trades():
            if not needle:
                break
            sc = _matches([entry.name_zh, entry.name_en, *entry.aliases])
            if sc >= 3:
                matched_trades.append(entry.to_dict())
            if len(matched_trades) >= limit:
                break

    return {
        "ontology_id": onto.get("ontology_id"),
        "version": onto.get("version"),
        "query": query,
        "matched_classes": [c for _, c in scored_classes[:limit]],
        "certified_metrics": [m for _, m in scored_metrics[:limit]],
        "matched_competency_questions": [q for _, q in scored_cqs[:limit]],
        "matched_bsdd_trades": matched_trades[:limit],
    }


def run_ontoflow_quality_gate() -> dict[str, Any]:
    """Execute OntoFlow & OOPS! (Ontology Pitfall Scanner) verification over bundled assets.

    Verifies:
    1. Every OWL class has bilingual labels, definitions, valid upper module, and acyclic parent chain.
    2. Disjointness axioms reference valid classes and contain no self-disjoint contradictions.
    3. Every object property has valid ``domain`` and ``range`` classes (0 dangling references).
    4. Every SHACL shape has non-empty constraints and valid severity.
    5. Every Competency Question maps 100% to existing ontology classes and SHACL shapes.
    6. Every bSDD trade has valid wage bounds (min > 0, max >= min) and unique normalized aliases.
    """
    onto = load_ontology_doc()
    shacl_doc = load_shacl_shapes_doc()
    cqs_doc = load_competency_questions_doc()
    trades_doc = load_trade_dictionary_doc()

    critical_pitfalls: list[str] = []
    important_pitfalls: list[str] = []

    upper_ids = {str(m["id"]) for m in onto.get("upper_modules", [])}
    classes = onto.get("classes", [])
    class_by_id = {str(c["id"]): c for c in classes}

    for cls in classes:
        cid = str(cls.get("id") or "")
        if not cid:
            critical_pitfalls.append("OOPS-P01: Anonymous class missing id")
            continue
        if not str(cls.get("label_zh") or "").strip() or not str(cls.get("label_en") or "").strip():
            important_pitfalls.append(f"OOPS-P08: Class {cid} missing bilingual label")
        if not str(cls.get("definition_zh") or "").strip():
            important_pitfalls.append(f"OOPS-P08: Class {cid} missing formal definition")
        if str(cls.get("upper_module") or "") not in upper_ids:
            critical_pitfalls.append(f"OOPS-P04: Class {cid} linked to unknown upper_module")
        for disj in cls.get("disjoint_with", []):
            if disj == cid:
                critical_pitfalls.append(f"OOPS-P06: Self-disjoint contradiction on {cid}")
            elif disj not in class_by_id:
                critical_pitfalls.append(f"OOPS-P04: Class {cid} disjoint_with unknown {disj}")

        # Cycle check on internal parent_class chain.
        visited: set[str] = {cid}
        parent = str(cls.get("parent_class") or "")
        while parent in class_by_id:
            if parent in visited:
                critical_pitfalls.append(f"OOPS-P06: Inheritance cycle detected involving {cid}")
                break
            visited.add(parent)
            parent = str(class_by_id[parent].get("parent_class") or "")

    for prop in onto.get("object_properties", []):
        pid = str(prop.get("id") or "")
        dom = str(prop.get("domain") or "")
        rng = str(prop.get("range") or "")
        if dom not in class_by_id:
            critical_pitfalls.append(f"OOPS-P11: Property {pid} has unknown domain {dom}")
        if rng not in class_by_id:
            critical_pitfalls.append(f"OOPS-P11: Property {pid} has unknown range {rng}")

    shapes = shacl_doc.get("shapes", [])
    shape_ids = {str(s.get("shape_id")) for s in shapes}
    for shape in shapes:
        sid = str(shape.get("shape_id") or "")
        if not shape.get("constraints"):
            important_pitfalls.append(f"SHACL-001: Shape {sid} declares zero constraints")
        if shape.get("severity") not in {"Violation", "Warning", "Info"}:
            critical_pitfalls.append(f"SHACL-002: Shape {sid} has invalid severity")

    cqs = cqs_doc.get("questions", [])
    grounded_cqs = 0
    for cq in cqs:
        cq_id = str(cq.get("cq_id") or "")
        t_classes = cq.get("target_classes", [])
        r_shapes = cq.get("required_shapes", [])
        missing_cls = [c for c in t_classes if c not in class_by_id]
        missing_shp = [s for s in r_shapes if s not in shape_ids]
        if missing_cls:
            critical_pitfalls.append(f"CQ-GROUND-01: {cq_id} references unknown classes {missing_cls}")
        if missing_shp:
            critical_pitfalls.append(f"CQ-GROUND-02: {cq_id} references unknown shapes {missing_shp}")
        if t_classes and not missing_cls and not missing_shp:
            grounded_cqs += 1

    seen_aliases: dict[str, str] = {}
    trades = trades_doc.get("trades", [])
    for tr in trades:
        tid = str(tr.get("trade_id") or "")
        w_min = float(tr.get("daily_wage_min", 0))
        w_max = float(tr.get("daily_wage_max", 0))
        if w_min <= 0 or w_max < w_min:
            critical_pitfalls.append(f"BSDD-001: Trade {tid} has invalid wage range [{w_min}, {w_max}]")
        for tok in (tr.get("name_zh", ""), *tr.get("aliases", [])):
            nk = _norm_term(str(tok))
            if not nk:
                continue
            prev = seen_aliases.get(nk)
            if prev is not None and prev != tid:
                important_pitfalls.append(
                    f"BSDD-002: Duplicate trade alias {tok!r} shared by {prev} and {tid}"
                )
            seen_aliases[nk] = tid

    cq_coverage = (grounded_cqs / len(cqs)) if cqs else 0.0
    passed = len(critical_pitfalls) == 0 and len(important_pitfalls) == 0 and cq_coverage >= 0.95

    return {
        "passed": passed,
        "ontology_id": onto.get("ontology_id"),
        "version": onto.get("version"),
        "certification_status": onto.get("certification_status"),
        "stats": {
            "upper_module_count": len(upper_ids),
            "class_count": len(classes),
            "object_property_count": len(onto.get("object_properties", [])),
            "certified_metric_count": len(onto.get("certified_metrics", [])),
            "kinetic_action_count": len(onto.get("kinetic_actions", [])),
            "shacl_shape_count": len(shapes),
            "bsdd_trade_count": len(trades),
            "competency_question_count": len(cqs),
            "cq_grounding_coverage": round(cq_coverage, 4),
        },
        "oops_critical_pitfalls": critical_pitfalls,
        "oops_important_pitfalls": important_pitfalls,
    }

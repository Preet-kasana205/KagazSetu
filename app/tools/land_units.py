"""Deterministic regional land-unit converter for Indian Khatauni/Bhulekh/Satbara/Patta records."""

from __future__ import annotations

import re

from app.data.seed_rules import LAND_UNIT_TABLES
from app.schemas import LandConversionSummary, StateCode

# Map Devanagari & colloquial spellings to canonical English unit keys
_HINDI_UNIT_ALIASES: dict[str, str] = {
    "हेक्टेयर": "hectare",
    "हेक्टेर": "hectare",
    "एकड़": "acre",
    "एकड": "acre",
    "पक्का बीघा": "pucca bigha",
    "कच्चा बीघा": "kaccha bigha",
    "बीघा": "bigha",
    "बिघा": "bigha",
    "बिस्वा": "biswa",
    "बिसवा": "biswa",
    "बिस्वांसी": "biswansi",
    "कट्ठा": "katha",
    "कठ्ठा": "katha",
    "धुर": "dhur",
    "डिसमिल": "dismil",
    "गुंठा": "guntha",
    "गुंटा": "guntha",
    "सेंट": "cent",
    "वर्ग मीटर": "sq_meter",
}

_PAIR_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(pucca\s+bigha|kaccha\s+bigha|hectares?|ha|acres?|bighas?|biswansi|biswas?|katthas?|kathas?|dhurs?|dismils?|decimals?|gunthas?|guntas?|cents?|ares?|grounds?|sq[\s_]*meters?|r)\b",
    re.IGNORECASE,
)


def _normalize_expression(expr: str) -> str:
    text = expr.strip()
    for hi, en in _HINDI_UNIT_ALIASES.items():
        text = text.replace(hi, f" {en} ")
    return re.sub(r"\s+", " ", text).strip()


def convert_land_area_to_hectares(
    raw_expression: str,
    state: StateCode = "UP",
    district: str = "Varanasi",
    min_required_hectares: float = 0.01,
    land_table_override: dict | None = None,
) -> LandConversionSummary:
    """Parse regional Indian land expressions (e.g., '2 Bigha 5 Biswa') into standard hectares."""
    table = land_table_override or LAND_UNIT_TABLES.get(state, LAND_UNIT_TABLES["UP"])
    units_map: dict[str, float] = dict(table["units_to_hectare"])

    # Apply district override if explicitly configured
    district_key = district.strip().lower()
    for override_key, override_units in table.get("district_overrides", {}).items():
        if override_key in district_key:
            units_map.update(override_units)

    normalized = _normalize_expression(raw_expression)
    matches = _PAIR_RE.findall(normalized)

    if not matches:
        # Try bare float assuming hectares if nothing matched
        bare = re.search(r"(\d+(?:\.\d+)?)", normalized)
        if bare:
            val = float(bare.group(1))
            return LandConversionSummary(
                raw_expression=raw_expression,
                state=state,
                district=district,
                hectares=round(val, 4),
                conversion_formula=f"{val} (unit unspecified; assumed hectares — verify on Khatauni)",
                rule_citation=table["citation"],
                scheme_threshold_check="NEEDS_HUMAN_REVIEW: Land unit was omitted in document text.",
            )
        return LandConversionSummary(
            raw_expression=raw_expression,
            state=state,
            district=district,
            hectares=0.0,
            conversion_formula="Unparseable land expression",
            rule_citation=table["citation"],
            scheme_threshold_check="BLOCKER: Could not parse land area into hectares.",
        )

    total_ha = 0.0
    formula_parts: list[str] = []
    for num_str, raw_unit in matches:
        qty = float(num_str)
        unit_norm = re.sub(r"\s+", " ", raw_unit.lower().strip())
        # Singularize common English plurals
        if unit_norm not in units_map and unit_norm.endswith("s"):
            unit_norm = unit_norm[:-1]
        unit_norm = unit_norm.replace("sq meter", "sq_meter")
        factor = units_map.get(unit_norm)
        if factor is None:
            formula_parts.append(f"{qty} {raw_unit} (UNKNOWN UNIT)")
            continue
        subtotal = qty * factor
        total_ha += subtotal
        formula_parts.append(f"{qty} {unit_norm} x {factor} = {subtotal:.4f} ha")

    total_ha = round(total_ha, 4)
    if total_ha >= min_required_hectares:
        threshold_msg = (
            f"PASS: Converted area {total_ha:.4f} ha meets minimum threshold ({min_required_hectares} ha) "
            f"for standard portal hectare entry."
        )
    else:
        threshold_msg = (
            f"BLOCKER: Converted area {total_ha:.4f} ha is below minimum threshold ({min_required_hectares} ha)."
        )

    return LandConversionSummary(
        raw_expression=raw_expression,
        state=state,
        district=district,
        hectares=total_ha,
        conversion_formula=" + ".join(formula_parts) + f" = {total_ha:.4f} ha",
        rule_citation=table["citation"],
        scheme_threshold_check=threshold_msg,
    )

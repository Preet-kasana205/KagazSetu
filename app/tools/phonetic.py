"""Deterministic Devanagari/Latin phonetic & transliteration name matcher for Indian documents."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

# Lightweight Devanagari -> ITRANS-like Latin mapping for rural Hindi/Bhojpuri/Marathi names
_DEVANAGARI_VOWELS: dict[str, str] = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
}
_DEVANAGARI_MATRAS: dict[str, str] = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
    "ं": "n", "ँ": "n", "ः": "h", "्": "",
}
_DEVANAGARI_CONSONANTS: dict[str, str] = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ळ": "l",
    "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
}

_HONORIFICS = {"shri", "sri", "smt", "shrimati", "mr", "mrs", "ms", "ku", "kumari", "md", "mohd", "late", "sw"}


def transliterate_devanagari(text: str) -> str:
    """Convert Devanagari characters to basic Latin phonetic representation."""
    out: list[str] = []
    chars = list(text)
    n = len(chars)
    i = 0
    while i < n:
        ch = chars[i]
        if ch in _DEVANAGARI_CONSONANTS:
            out.append(_DEVANAGARI_CONSONANTS[ch])
            nxt = chars[i + 1] if i + 1 < n else ""
            if nxt in _DEVANAGARI_MATRAS:
                out.append(_DEVANAGARI_MATRAS[nxt])
                i += 2
                continue
            # Inherent 'a' unless at end of word or followed by space/punctuation
            if nxt and nxt not in " \t\n.,-/()":
                out.append("a")
        elif ch in _DEVANAGARI_VOWELS:
            out.append(_DEVANAGARI_VOWELS[ch])
        elif ch in _DEVANAGARI_MATRAS:
            out.append(_DEVANAGARI_MATRAS[ch])
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def normalize_indian_name(name: str | None) -> str:
    """Normalize honorifics, Devanagari script, punctuation, and whitespace."""
    if not name:
        return ""
    latin = transliterate_devanagari(name).lower()
    latin = re.sub(r"[^a-z\s]", " ", latin)
    tokens = [tok for tok in latin.split() if tok and tok not in _HONORIFICS]
    return " ".join(tokens)


def phonetic_key(name: str | None) -> str:
    """Compute an Indian phonetic skeleton robust to common Hindi/English spelling drift."""
    norm = normalize_indian_name(name)
    if not norm:
        return ""
    s = norm.replace(" ", "")
    # Common rural transliteration equivalences (e.g., Shyamlal/Syamlal, Devi/Dewi, Yadav/Jadav, Praveen/Pravin)
    replacements = [
        ("ee", "i"),
        ("oo", "u"),
        ("aa", "a"),
        ("ae", "e"),
        ("ph", "f"),
        ("bh", "b"),
        ("dh", "d"),
        ("gh", "g"),
        ("jh", "j"),
        ("kh", "k"),
        ("th", "t"),
        ("chh", "ch"),
        ("sh", "s"),
        ("w", "v"),
        ("z", "j"),
        ("q", "k"),
        ("c", "k"),
        ("y", "i"),
    ]
    for old, new in replacements:
        s = s.replace(old, new)
    # Collapse duplicate consecutive letters (e.g., 'kumarr' -> 'kumar', 'singhh' -> 'singh')
    s = re.sub(r"(.)\1+", r"\1", s)
    return s


def compare_indian_names(name_a: str | None, name_b: str | None) -> dict[str, object]:
    """Compare two Indian names and classify as MATCH, PHONETIC_DRIFT, or MISMATCH.

    Returns a dictionary suitable for ADK tool calling and deterministic auditing.
    """
    norm_a = normalize_indian_name(name_a)
    norm_b = normalize_indian_name(name_b)
    if not norm_a or not norm_b:
        return {
            "status": "MISSING",
            "similarity": 0.0,
            "normalized_a": norm_a,
            "normalized_b": norm_b,
            "phonetic_a": phonetic_key(name_a),
            "phonetic_b": phonetic_key(name_b),
            "reason": "One or both names are missing.",
        }

    # Exact normalized match (ignoring spaces & honorifics)
    compact_a = norm_a.replace(" ", "")
    compact_b = norm_b.replace(" ", "")
    if norm_a == norm_b:
        return {
            "status": "MATCH",
            "similarity": 1.0,
            "normalized_a": norm_a,
            "normalized_b": norm_b,
            "phonetic_a": phonetic_key(name_a),
            "phonetic_b": phonetic_key(name_b),
            "reason": "Exact normalized match.",
        }

    key_a = phonetic_key(name_a)
    key_b = phonetic_key(name_b)
    raw_ratio = SequenceMatcher(None, compact_a, compact_b).ratio()
    phonetic_ratio = SequenceMatcher(None, key_a, key_b).ratio()

    # Token-order independent similarity (handles 'Yadav Ram Kumar' vs 'Ram Kumar Yadav')
    sorted_a = "".join(sorted(norm_a.split()))
    sorted_b = "".join(sorted(norm_b.split()))
    reordered_ratio = SequenceMatcher(None, sorted_a, sorted_b).ratio()

    score = round(max(raw_ratio, phonetic_ratio, reordered_ratio), 3)

    if compact_a == compact_b:
        status = "PHONETIC_DRIFT"
        reason = "Spacing difference only (e.g., joined first and middle name); PFMS strict string match may still reject."
    elif key_a == key_b or score >= 0.78:
        status = "PHONETIC_DRIFT"
        reason = f"Phonetic or transliteration drift detected (similarity={score:.2f}); same person likely, but portals often reject."
    else:
        status = "MISMATCH"
        reason = f"Substantial name discrepancy (similarity={score:.2f}); requires correction before filing."

    return {
        "status": status,
        "similarity": score,
        "normalized_a": norm_a,
        "normalized_b": norm_b,
        "phonetic_a": key_a,
        "phonetic_b": key_b,
        "reason": reason,
    }

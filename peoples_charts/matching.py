"""Comparing names. Pure functions with no database access."""

import re
import unicodedata
from difflib import SequenceMatcher

from .textparse import clean

# Words that mark a different release of the same thing, not a different thing.
_NOISE = r"(?:re-?master(?:ed)?|radio (?:edit|version)|single version|album version|original version|explicit|clean version)"
_NOISE_PARENS = re.compile(rf"\s*[(\[][^()\[\]]*\b{_NOISE}\b[^()\[\]]*[)\]]")
_NOISE_SUFFIX = re.compile(rf"\s+-\s+[^-]*\b{_NOISE}\b[^-]*$")
_FEATURE_PARENS = re.compile(r"\s*[(\[]\s*(?:feat\.?|ft\.?|featuring|with|w/)\s[^()\[\]]*[)\]]")
_FEATURE_SUFFIX = re.compile(r"\s+(?:feat\.?|ft\.|featuring)\s.*$")
_NUMBERS = re.compile(r"\d+|\b(?:ii|iii|iv|vi|vii|viii|ix)\b")


def _plain(text):
    decomposed = unicodedata.normalize("NFKD", clean(text))
    lowered = "".join(c for c in decomposed if not "̀" <= c <= "ͯ").lower()
    lowered = re.sub(r"['’‘`]", "", lowered.replace("&", " and "))
    # Keep letters, marks and numbers of every language.
    words = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in lowered)
    return " ".join(words.split()) or " ".join(lowered.split())  # symbol-only titles: "÷", "+"


def _drop_article(text):
    return text[4:] if text.startswith("the ") and len(text) > 4 else text


def normalize_title(title):
    stripped = clean(title).lower()
    for pattern in (_FEATURE_PARENS, _FEATURE_SUFFIX, _NOISE_PARENS, _NOISE_SUFFIX):
        stripped = pattern.sub("", stripped)
    return _drop_article(_plain(stripped or title))


def normalize_creator(creator):
    stripped = _FEATURE_SUFFIX.sub("", _FEATURE_PARENS.sub("", clean(creator).lower()))
    if not creator:
        return ""
    plain = _plain(stripped or creator)
    # "A & B", "A and B" and "A, B" are the same credit.
    joined = " ".join(word for word in plain.split() if word != "and")
    return _drop_article(joined or plain)


def credits_match(a, b):
    """'ada vale' and 'ada vale june park' are the same credit."""
    return a == b or a.startswith(b + " ") or b.startswith(a + " ")


def base_title(title):
    """The title without bracketed or dashed qualifiers such as '(Live)' or '- Remix'."""
    shorter = re.sub(r"\s*[(\[][^()\[\]]*[)\]]", "", title)
    shorter = re.split(r"\s+-\s+", shorter)[0]
    return normalize_title(shorter or title)


def compare(a, b):
    """
    How likely are two items to be the same thing?
    a and b are dicts with title, key_title, key_creator, base.
    Returns (confidence 0-100, reason) or None.
    """
    if _NUMBERS.findall(a["key_title"]) != _NUMBERS.findall(b["key_title"]):
        return None  # "Part 1" is not "Part 2"

    ta, tb, ca, cb = a["key_title"], b["key_title"], a["key_creator"], b["key_creator"]
    if ca and ta == cb and tb == ca and ta != ca:
        return 96, "Title and creator are swapped"

    same_credit = not ca or not cb or credits_match(ca, cb)
    if ta == tb:
        return (88, "Same title and creator") if same_credit else (45, "Same title, different creator")
    if not same_credit:
        return None
    if ta.replace(" ", "") == tb.replace(" ", ""):
        return 95, "Only spacing differs"
    if sorted(ta.split()) == sorted(tb.split()):
        return 90, "Same words in a different order"
    if a["base"] == b["base"]:
        return 65, "May be a different version"
    if min(len(ta), len(tb)) > 3:
        matcher = SequenceMatcher(None, ta, tb, autojunk=False)
        if matcher.quick_ratio() >= 0.84 and (ratio := matcher.ratio()) >= 0.84:
            return round(ratio * 94), "Spelling is very close"
    return None

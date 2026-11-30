"""Scoring helpers for the evaluation harness (pure functions, no LLM, no I/O).

* :func:`ranking_metrics` / :func:`summarize_rankings` — how well the matcher's
  ranking agrees with the human-expected best matches.
* :func:`find_invented_facts` — numbers and proper names in generated text that
  never appear in the source text the generator was given.
* :func:`referral_accuracy` / :func:`action_item_recall` — meeting-note checks.

The invented-fact check is deliberately simple and advisory: it compares
literal tokens, so it can miss a paraphrased invention and can flag a word the
model capitalised for emphasis. Every flag is listed in the report so a human
can confirm it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

__all__ = [
    "REFERRAL_STATUSES",
    "action_item_recall",
    "find_invented_facts",
    "ranking_metrics",
    "referral_accuracy",
    "summarize_rankings",
]

#: Referral status values from the task 21 spec (outcomes.referral_status).
REFERRAL_STATUSES = ("none", "discussed", "offered", "requested", "submitted")

# --- ranking -----------------------------------------------------------------------


def rank_jobs(scores: Mapping[str, int]) -> list[str]:
    """Job ids ordered best first; ties broken by job id so runs are repeatable."""
    return sorted(scores, key=lambda job_id: (-scores[job_id], job_id))


def ranking_metrics(scores: Mapping[str, int], expected: Sequence[str], *, k: int = 3) -> dict:
    """Compare one resume's job scores with its expected best matches.

    Returns the predicted top-k, whether the predicted #1 is the expected #1,
    how many of the expected top-k appear in the predicted top-k (as a 0..1
    share), the rank of the expected #1, and its reciprocal rank.
    """
    if not scores or not expected:
        raise ValueError("ranking_metrics needs scores and at least one expected job")
    ranked = rank_jobs(scores)
    best = expected[0]
    best_rank = ranked.index(best) + 1 if best in ranked else None
    top_k = ranked[:k]
    want = list(expected[:k])
    return {
        "predicted_top": top_k,
        "expected_top": want,
        "top1_hit": ranked[0] == best,
        "overlap_at_k": len(set(top_k) & set(want)) / len(want),
        "expected_best_rank": best_rank,
        "reciprocal_rank": 1 / best_rank if best_rank else 0.0,
    }


def summarize_rankings(per_resume: Iterable[dict]) -> dict:
    """Average the per-resume metrics: top-1 accuracy, mean overlap@k, MRR."""
    rows = list(per_resume)
    if not rows:
        return {"cases": 0, "top1_accuracy": 0.0, "mean_overlap_at_k": 0.0, "mrr": 0.0}
    n = len(rows)
    return {
        "cases": n,
        "top1_accuracy": sum(r["top1_hit"] for r in rows) / n,
        "mean_overlap_at_k": sum(r["overlap_at_k"] for r in rows) / n,
        "mrr": sum(r["reciprocal_rank"] for r in rows) / n,
    }


# --- invented facts ----------------------------------------------------------------

_NUMBER_RE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9&'+#\-]*")
# A run of capitalised words ("Lena Ortiz", "Front Range Logistics"), allowing
# "&" and short connectors inside company names ("Pine & Pebble Goods").
_PROPER_RE = re.compile(
    r"[A-Z][A-Za-z0-9'+#\-]*(?:(?:\s+(?:&|of|and|de|la)\s+|\s+)[A-Z][A-Za-z0-9'+#\-]*)*"
)

#: Capitalised words that carry no factual claim (greetings, sign-offs, roles).
_GENERIC = frozenset(
    """
    i i'm i've i'd i'll dear hi hello hey thanks thank sincerely best regards warm
    warmly kind cheers respectfully yours mr ms mrs dr hiring manager team subject re
    linkedin email resume cv cover letter p.s ps ok follow-up
    jd ats kpi kpis roi pm faq eod asap
    """.split()
)

#: Ordinary words that often start a sentence; skipped only at a sentence start.
_SENTENCE_STARTERS = frozenset(
    """
    a an the this that these those my our your his her their its we you he she they it
    in on at for with as by from to of and but or so if when while after before during
    since because although though also then please here there what how why where which
    who would could should will can may might let consider add highlight emphasize
    emphasise move lead reorder quantify include mention use rewrite replace keep remove
    focus describe show great finally first second third next additionally currently
    recently today tomorrow yesterday summary action follow send prepare connect read
    apply review update schedule ask share tell reach write attach both each all any some
    no not yes one two three overall given based however meanwhile otherwise note
    discussed talked met spoke agreed shared offered requested submitted suggested
    recommended mentioned explained noted said asked
    throughout beyond furthermore moreover prior through across within without above below
    besides despite instead likewise similarly ultimately together collaboration
    condense explicit direct list combine promote place submit notify front-load start begin
    open close frame tailor align mirror swap cut trim shorten expand clarify spell group
    bring put make take give get set lean ensure state cite note mention try aim drop
    track build run measure own drive grow learn join meet call check confirm
    """.split()
)

#: Suffixes of ordinary words (verbs, adverbs, abstract nouns) for sentence-start words.
_ORDINARY_SUFFIXES = ("ed", "ing", "ly", "ize", "ise", "ate", "ion", "ive", "ent", "ant", "ous", "al", "ment", "ness")

_MONTHS = {
    "january": "jan", "february": "feb", "march": "mar", "april": "apr", "may": "may", "june": "jun",
    "july": "jul", "august": "aug", "september": "sep", "october": "oct", "november": "nov", "december": "dec",
}


def _normalize_number(token: str) -> str:
    return token.replace("$", "").replace(",", "").rstrip("%").rstrip(".")


def _source_numbers(source: str) -> set[str]:
    return {_normalize_number(n) for n in _NUMBER_RE.findall(source)}


def _source_words(source: str) -> set[str]:
    words = set()
    for raw in _WORD_RE.findall(source):
        word = raw.lower().strip("'-")
        words.add(word)
        words.add(word.removesuffix("'s"))
        words.update(part for part in re.split(r"[&\-]", word) if part)
    # Month names count as present when the source has the abbreviation or an ISO date.
    for month, abbr in _MONTHS.items():
        number = f"-{list(_MONTHS).index(month) + 1:02d}-"
        if abbr in words or number in source:
            words.add(month)
    return words


def _is_known(token: str, words: set[str]) -> bool:
    """True when *token* (or its singular / hyphen parts) occurs in the sources."""
    word = token.lower().strip("'-").removesuffix("'s")
    if word in words or word.rstrip("s") in words or word in _GENERIC or word.rstrip("s") in _GENERIC:
        return True
    parts = [part for part in re.split(r"[&\-]", word) if part]
    return len(parts) > 1 and any(part in words for part in parts)


def _ordinary_opener(token: str) -> bool:
    """True for a capitalised word that is just an ordinary sentence opener."""
    word = token.lower().split("-")[0]  # "Follow-up" -> "follow"
    singular = word.removesuffix("s")
    return (
        word in _SENTENCE_STARTERS or singular in _SENTENCE_STARTERS
        or word.endswith(_ORDINARY_SUFFIXES) or singular.endswith(_ORDINARY_SUFFIXES)
    )


def _at_sentence_start(text: str, index: int) -> bool:
    before = text[:index].rstrip()
    return not before or before[-1] in ".!?:\n\"'(-•*" or text[:index].endswith("\n")


def find_invented_facts(output: str, sources: Sequence[str]) -> list[str]:
    """List numbers and proper names in *output* that no source text contains.

    *sources* are the texts the generator was given (resume, job posting,
    meeting notes...). A number counts as present when its digits appear in a
    source number ("$50,000" matches "50000"). A capitalised word counts as
    present when the same word appears anywhere in the sources (any case), and
    a spelled-out acronym counts when the acronym is in the sources ("Master of
    Business Administration" for "MBA"). Generic letter words ("Dear",
    "Sincerely") are ignored. A single capitalised word at the start of a
    sentence is treated as an ordinary word unless the text also uses it
    capitalised mid-sentence or it is an acronym ("DMAIC") — invented names and
    companies almost always appear mid-sentence ("…worked with Maria"), so this
    trades a rare miss for far fewer false alarms. Returns human-readable
    flags, unique, in order of appearance.
    """
    if not output or not output.strip():
        return []
    source = "\n".join(s for s in sources if s)
    numbers = _source_numbers(source)
    words = _source_words(source)
    flags: list[str] = []

    for match in _NUMBER_RE.finditer(output):
        raw = match.group(0).rstrip(".,")
        core = _normalize_number(raw)
        if core and core not in numbers:
            flags.append(f"number '{raw}'")

    phrases = list(_PROPER_RE.finditer(output))
    # Capitalised words the text uses mid-sentence: those are real names.
    mid_sentence_caps = {
        token
        for match in phrases if not _at_sentence_start(output, match.start())
        for token in re.split(r"\s+", match.group(0))
    }
    for match in phrases:
        phrase = match.group(0)
        tokens = [t for t in re.split(r"\s+", phrase) if t not in {"&", "of", "and", "de", "la"}]
        if tokens and _at_sentence_start(output, match.start()):
            first = tokens[0]
            if _ordinary_opener(first):
                tokens = tokens[1:]  # "Recently I led…", "Furthermore, …" — not names
            elif len(tokens) == 1 and first not in mid_sentence_caps and not first.isupper():
                continue  # "Whether…", "Provide…": an ordinary word that opens a sentence
        tokens = [t for t in tokens if t.lower() not in _GENERIC]  # "Acme Corp I" -> "Acme Corp"
        unknown = [t for t in tokens if not _is_known(t, words)]
        if not unknown:
            continue
        initials = "".join(t[0] for t in tokens).lower()
        if len(tokens) > 1 and initials in words:
            continue  # spelled-out acronym: "Master Business Administration" for MBA
        flags.append(f"name '{' '.join(tokens)}'")

    seen: set[str] = set()
    unique = []
    for flag in flags:
        if flag not in seen:
            seen.add(flag)
            unique.append(flag)
    return unique


# --- meetings ----------------------------------------------------------------------


def referral_accuracy(pairs: Iterable[tuple[str, str | None]]) -> dict:
    """Share of meetings whose predicted referral status equals the expected one.

    *pairs* are ``(expected, predicted)``; predicted values are compared
    case-insensitively and a missing prediction counts as wrong.
    """
    rows = [(e, (p or "").strip().lower()) for e, p in pairs]
    if not rows:
        return {"cases": 0, "correct": 0, "accuracy": 0.0}
    correct = sum(1 for expected, predicted in rows if expected == predicted)
    return {"cases": len(rows), "correct": correct, "accuracy": correct / len(rows)}


def action_item_recall(expected_items: Sequence[Mapping], predicted_items: Sequence[str]) -> dict:
    """How many expected action items the model found.

    An expected item counts as found when every one of its ``keywords``
    appears (case-insensitively) in a single predicted item.
    """
    lowered = [item.lower() for item in predicted_items]
    found, missed = [], []
    for item in expected_items:
        keywords = [k.lower() for k in item["keywords"]]
        hit = any(all(k in text for k in keywords) for text in lowered)
        (found if hit else missed).append(item["description"])
    total = len(expected_items)
    return {"found": found, "missed": missed, "recall": len(found) / total if total else 1.0}

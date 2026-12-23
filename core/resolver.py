"""Map a typed or spoken app name, including typos and learned aliases, onto the installed-app catalog."""
import difflib
import re
from dataclasses import dataclass, field
from typing import Optional

_FILLER = re.compile(r"\b(the|app|application|program)\b")


def normalise(text: str) -> str:
    return " ".join(_FILLER.sub(" ", text.lower().strip()).split())


@dataclass
class Resolution:
    entry: Optional[dict]
    suggestions: list = field(default_factory=list)


def resolve_app(query: str, catalog: list, blocked: set, aliases: Optional[dict] = None) -> Resolution:
    q = normalise(query or "")
    if not q:
        return Resolution(None)
    usable = [e for e in catalog if e["name"].lower() not in blocked]
    by_name = {normalise(e["name"]): e for e in usable}
    if aliases and q in aliases and normalise(aliases[q]) in by_name:   # learned or taught
        return Resolution(by_name[normalise(aliases[q])])
    if q in by_name:                                                    # exact
        return Resolution(by_name[q])
    contains = [n for n in by_name if q in n]                           # "calc" -> "calculator"
    if len(contains) == 1:
        return Resolution(by_name[contains[0]])
    if len(contains) > 1:                                               # shared fragment: ask
        return Resolution(None, [by_name[n]["name"] for n in contains[:3]])
    close = difflib.get_close_matches(q, list(by_name), n=3, cutoff=0.7)  # typos
    if len(close) == 1:
        return Resolution(by_name[close[0]])
    if len(close) > 1:                                                  # clear winner only
        scores = [difflib.SequenceMatcher(None, q, n).ratio() for n in close]
        if scores[0] - scores[1] >= 0.1:
            return Resolution(by_name[close[0]])
    picks = close
    return Resolution(None, [by_name[n]["name"] for n in picks[:3]])

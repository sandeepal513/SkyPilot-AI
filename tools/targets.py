"""Local, conservative matching of screen labels. All coordinates are physical pixels."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
import unicodedata


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def words(text):
    return set(re.findall(r"\w+", normalize(text)))


@dataclass(frozen=True)
class Region:
    text: str
    box: tuple
    confidence: float = 1.0

    @property
    def point(self):
        l, t, r, b = self.box
        return (l + r) // 2, (t + b) // 2


@dataclass(frozen=True)
class Control:
    name: str
    role: str
    box: tuple
    identity: tuple
    enabled: bool
    container: str = ""


@dataclass(frozen=True)
class Target:
    region: Region
    control: Control | None = None

    def stable(self, newer):
        return (self.control == newer.control and
                normalize(self.region.text) == normalize(newer.region.text) and
                all(abs(a - b) <= 3 for a, b in zip(self.region.box, newer.region.box)))


class Clarify(Exception):
    """No input should be sent or automatically retried."""


def related(label, region):
    key, text = normalize(label), normalize(region.text)
    return key == text or key in text or (
        len(key) >= 4 and abs(len(key) - len(text)) <= 3 and
        SequenceMatcher(None, key, text).ratio() >= .78)


def neighbours(region, lines, row_only=False):
    """Prefer labels on the same row, plus nearby column headings."""
    x, y = region.point
    _, t, _, b = region.box
    for line in lines:
        if line == region:
            continue
        _, c, _, e = line.box
        h = max(12, b - t, e - c)
        dx, dy = abs(x - line.point[0]), abs(y - line.point[1])
        if (dy <= .7 * h and dx <= 22 * h) or (not row_only and dx <= 5 * h and dy <= 4 * h):
            yield line


def choose(label, goal, lines, controls):
    key = normalize(label)
    candidates = [Target(line, controls.get(line.point)) for line in lines if related(label, line)]
    if not candidates:
        raise Clarify(f"I could not see '{label}'. Check the screen or give the full label.")

    def describe(target):
        region, control = target.region, target.control
        role = control.role if control else "text"
        return f"{region.text[:45]} ({role} at {region.point[0]}, {region.point[1]})"

    def ask(options):
        examples = " / ".join(describe(o) for o in options[:5])
        raise Clarify(f"Which target? {examples}. Repeat the command with the full label, "
                      "a nearby label or a direction such as leftmost.")

    # Long OCR lines and approximate spellings are suggestions only.
    exact = [o for o in candidates if normalize(o.region.text) == key]
    if not exact:
        ask(candidates)
    options = exact
    command = normalize(goal)
    if re.search(r"\b(?:right|middle)[ -]click\b", command):
        raise Clarify("Only primary-button actions are supported. Please specify the label.")
    # Explicit quoted labels in a direct click request must survive planning intact.
    quoted = re.match(r"""(?:please )?(?:double[ -]?)?click (?:on )?["']([^"']+)["']""", command)
    if quoted and quoted[1] != key:
        ask(options)
    direct = re.fullmatch(r"(?:please )?(?:double[ -]?)?click (?:on )?(?:the )?(.+)", command)
    if direct and not quoted and re.search(r"\w", key):
        # A model must not turn "click Save" into "Save as" or vice versa.
        phrase = re.split(r"\b(?:near|beside|next to|in the row with)\b", direct[1])[0].strip()
        if not re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", phrase):
            ask(options)
        if any(normalize(line.text) == phrase and phrase != key for line in lines):
            ask(options)
        # Reject a truncated request even if OCR missed the longer label.
        suffix = phrase.removeprefix(key).strip(" .!?")
        if phrase.startswith(key + " ") and suffix and not re.match(
                r"(?:on|in|at|for|from|button|link|menu|checkbox|tab|please|and|then|"
                r"leftmost|rightmost|topmost|bottommost)\b", suffix):
            ask(options)
    remainder = re.sub(r"(?<!\w)" + re.escape(key) + r"(?!\w)", " ", command, count=1)
    near = re.search(r"\b(near|beside|next to|in the row with)\s+(.+)", remainder)
    hints = words(remainder[:near.start()] if near else remainder)
    for axis, first, last in [(0, {"left", "leftmost"}, {"right", "rightmost"}),
                              (1, {"top", "upper", "topmost"}, {"bottom", "lower", "bottommost"})]:
        low, high = bool(first & hints), bool(last & hints)
        if low == high or len(options) < 2:
            continue
        coordinate = (min if low else max)(o.region.point[axis] for o in options)
        options = [o for o in options if abs(o.region.point[axis] - coordinate) <= 8]

    for role in ("button", "link", "menu", "checkbox", "tab"):
        if role in hints:
            options = [o for o in options if o.control and o.control.role == role]
    if near:
        required = words(near[2]) - {"the", "label", "please"}
        if not required:
            ask(exact)
        def has_context(option):
            nearby = neighbours(option.region, lines, near[1] == "in the row with")
            return any(n.confidence >= .70 and required <= words(n.text) for n in nearby)

        options = [o for o in options if has_context(o)]
    if len(options) > 1:
        # Only use distinctive words supplied by the user. No top-to-bottom tiebreak.
        hints -= set("click double on the a in for at please open near next to beside row with "
                     "button link menu checkbox tab left right top bottom upper lower".split())

        def evidence(option):
            context = [n.text for n in neighbours(option.region, lines) if n.confidence >= .70]
            if option.control:
                context.append(option.control.container)
            return hints and hints <= words(" ".join(context))

        matches = [o for o in options if evidence(o)]
        if len(matches) == 1:
            options = matches
    if len(options) != 1:
        ask(options or exact)
    chosen = options[0]
    control = chosen.control
    # A live accessibility name corroborates a moderately uncertain reading.
    threshold = .65 if control and normalize(control.name) == key else .80
    if chosen.region.confidence < threshold:
        raise Clarify(f"Low OCR confidence for {describe(chosen)}. Enlarge the label and retry.")
    if control and (not control.enabled or normalize(control.name) != key):
        raise Clarify(f"The control at {chosen.region.point} is disabled or its accessible "
                      f"name differs from '{label}'. Check the full label.")
    return chosen


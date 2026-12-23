"""Recognize a Windows Search Best match even if the result's UIA ID changes."""
from tools.targets import normalize


def best_app(lines, name):
    lines = [line for line in lines if line.confidence >= .60]
    headings = [line for line in lines if normalize(line.text) == "best match"]
    categories = [line for line in lines if normalize(line.text) in ("app", "desktop app")]
    matches = []
    for line in lines:
        if line.confidence < .70 or normalize(line.text) != normalize(name):
            continue
        left, top, _, bottom = line.box
        height = max(10, bottom - top)
        if not any(0 < top - h.box[3] < 3 * height and
                   -height < left - h.box[0] < 7 * height for h in headings):
            continue
        if not any(abs(left - c.box[0]) < height and
                   .5 * height < c.point[1] - line.point[1] < 2 * height for c in categories):
            continue
        matches.append(line.point)
    return matches[0] if len(matches) == 1 else None

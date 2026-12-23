"""Unambiguous single-action commands that need no screen or model round trip."""
import re


_CHROME = re.compile(
    r"(?:please\s+)?(?:(?:open|launch|start|switch to|go to|navia?gate to)\s+)?"
    r"(?:the\s+)?(?:(?:already\s+)?open(?:ed)?\s+)?(?:google\s+)?chrome"
    r"(?:\s+browser)?[,\s]+(?:(?:and|then|and then)\s+)?search(?:\s+for)?(?:\s+(.*))?",
    re.I,
)
_CREATE = re.compile(
    r"(?:please )?(?:create|make) (?:(?:a|one) )?(?:new )?(?:empty |blank )?"
    r"(?P<kind>(?:text |txt )?file|folder)(?: (?:in|on|at) (?:the |my )?(desktop|documents?|downloads?)(?: folder)?)?"
    r"(?: (?:name|named|called) (.+?))?"
    r"(?: (?:in|on|at) (?:the |my )?(desktop|documents?|downloads?)(?: folder)?)?",
    re.I,
)


def direct_action(goal):
    command = goal.strip()
    reverse = re.fullmatch(r"(?:please )?search (?:for )?(.+?) (?:in|on|using) (?:google )?chrome", command, re.I)
    if reverse:
        command = "open chrome and search for " + reverse[1]
    match = _CHROME.fullmatch(command)
    if match:
        query = (match[1] or "").strip()
        if len(query) >= 2 and query[0] == query[-1] and query[0] in "\"'":
            query = query[1:-1].strip()
        if not query:
            return {"tool": "clarify", "args": {"question": "What should I search for in Chrome?"}}
        if re.search(r"\b(?:and then|then|and (?:open|click|type|download|create))\b", query, re.I):
            return None
        return {"tool": "search_chrome", "args": {"query": query}}

    match = _CREATE.fullmatch(" ".join(command.rstrip(".").split()))
    if match and not (match[2] and match[4]):
        folder = match["kind"].lower() == "folder"
        name = match[3] or ("New Folder" if folder else "New File.txt")
        if re.search(r"\b(?:and|then|with|containing|inside|write|type)\b", name, re.I):
            return None
        if len(name) >= 2 and name[0] == name[-1] and name[0] in "\"'":
            name = name[1:-1].strip()
        if not name or "/" in name or "\\" in name:
            return None
        location = (match[2] or match[4] or "desktop").capitalize()
        if location in ("Download", "Document"):
            location += "s"
        if folder:
            return {"tool": "create_folder", "args": {"path": f"{location}/{name}"}}
        return {"tool": "create_file", "args": {"path": f"{location}/{name}", "text": ""}}
    return None


def single_file_request(goal):
    """Limit repeated writes even when a content request needs the planner."""
    return bool(re.search(r"\b(?:a|one|an) (?:\w+ ){0,3}file\b", goal, re.I)
                and not re.search(r"\b(?:files|another|second)\b", goal, re.I)
                and len(re.findall(r"\bfile\b", goal, re.I)) == 1)

"""Unambiguous single-action commands that need no screen or model round trip."""
import re


_IDE = re.compile(
    r"(?:please )?(?:open|launch|start) (?:google )?antigravity(?: ide)?"
    r"(?: (?:and |then |and then )?(?:create|make) (?:a )?(?:new )?project"
    r"(?: (?:in )?(?:any (?:location|lecation)|(?:my )?(desktop|documents|downloads)))?"
    r" (?:name|named|called) ([\w][\w .-]*))?", re.I)
_CAMERA = re.compile(
    r"(?:please )?(?:(?:open|launch|start) (?:the )?(?:windows )?camera(?: app)?"
    r" (?:and |then |and then )?)?(?:take|capture|snap) (?:a |one )?(?:picture|photo|selfie)[.!]?", re.I)
_BROWSER = re.compile(
    r"(?:please\s+)?(?:(?:open|launch|start|switch to|go to|navia?gate to)\s+)?"
    r"(?:the\s+)?(?:(?:already\s+)?open(?:ed)?\s+)?(?P<browser>(?:google\s+)?chrome|(?:(?:ms|microsoft)\s+)?edge)"
    r"(?:\s+browser)?[,\s]+(?:(?:and|adn|then|and then)\s+)?(?P<verb>search(?:\s+for)?|type)(?:\s+(?P<query>.*))?",
    re.I,
)
_CREATE = re.compile(
    r"(?:please )?(?:create|make) (?:(?:a|one) )?(?:new )?(?:empty |blank )?"
    r"(?P<kind>(?:text |txt )?file|folder)(?: (?:in|inside|on|at) (?:the |my |a )?(desktop|documents?|docuemnts?|downloads?)(?: folder)?)?"
    r"(?: (?:name|named|called) (.+?))?"
    r"(?: (?:in|inside|on|at) (?:the |my |a )?(desktop|documents?|docuemnts?|downloads?)(?: folder)?)?",
    re.I,
)


def direct_action(goal):
    command = goal.strip()
    ide = _IDE.fullmatch(" ".join(command.rstrip(".").split()))
    if ide:
        if not ide[2]:
            return {"tool": "open_application", "args": {"name": "Antigravity IDE"}}
        if re.search(r"\b(?:and|then|inside|with)\b", ide[2], re.I):
            return None
        root = (ide[1] or "Documents").capitalize()
        return {"tool": "create_project", "args": {"path": f"{root}/{ide[2]}"}}
    if _CAMERA.fullmatch(command):
        return {"tool": "take_photo", "args": {}}
    if re.fullmatch(r"(?:please )?(?:open|launch|start) (?:the )?(?:windows )?camera(?: app)?[.!]?", command, re.I):
        return {"tool": "open_application", "args": {"name": "Camera"}}
    reverse = re.fullmatch(r"(?:please )?search (?:for )?(.+?) (?:in|on|using) ((?:google )?chrome|(?:(?:ms|microsoft) )?edge)", command, re.I)
    if reverse:
        command = "open " + reverse[2] + " and search for " + reverse[1]
    match = _BROWSER.fullmatch(command)
    if match:
        edge = match["browser"].lower().endswith("edge")
        browser = "Edge" if edge else "Chrome"
        query = (match["query"] or "").strip()
        if len(query) >= 2 and query[0] == query[-1] and query[0] in "\"'":
            query = query[1:-1].strip()
        if not query:
            return {"tool": "clarify", "args": {"question": f"What should I search for in {browser}?"}}
        if re.search(r"\b(?:and then|then|and (?:open|click|type|download|create))\b", query, re.I):
            return None
        if match["verb"].lower() == "type":
            if edge:
                return None
            return {"tool": "type_chrome", "args": {"query": query}}
        return {"tool": "search_edge" if edge else "search_chrome", "args": {"query": query}}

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
        location = location.replace("Docuemnt", "Document")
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

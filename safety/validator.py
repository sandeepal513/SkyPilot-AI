"""Parse a model reply and check it against policy before anything runs."""
from core.actions import Action
from safety.permissions import Permissions


def validate(raw: dict, perms: Permissions) -> Action:
    """Raises ValueError (bad shape) or PermissionDenied (policy)."""
    action = Action.model_validate(raw)  # pydantic ValidationError is a ValueError
    a = action.args
    if action.tool in ("open_application", "close_application"):
        name = a.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("app name must be text")
        perms.resolve(name)
    elif action.tool == "create_project":
        if perms.resolve("Antigravity IDE")["name"].casefold() != "antigravity ide":
            raise PermissionDenied("Antigravity IDE must be installed and allowed.")
        perms.resolve_folder(a.get("path"))
    elif action.tool == "take_photo":
        if a or perms.resolve("Camera")["name"].casefold() != "camera":
            raise PermissionDenied("Taking a photo requires the Camera app.")
    elif action.tool in ("search_chrome", "type_chrome", "search_edge"):
        browser = "Microsoft Edge" if action.tool == "search_edge" else "Google Chrome"
        if perms.resolve(browser)["name"].casefold() != browser.casefold():
            raise PermissionDenied(f"{browser} is not an allowed installed app.")
        query = a.get("query")
        perms.check_text(query)
        if not query.strip() or not query.isprintable():
            raise ValueError("Provide a single line of search text.")
    elif action.tool == "open_created_file":
        if a or perms.resolve("Notepad")["name"].casefold() != "notepad":
            raise PermissionDenied("Opening the newly created file requires Notepad and no arguments.")
    elif action.tool == "create_folder":
        perms.resolve_folder(a.get("path"))
    elif action.tool == "show_desktop":
        pass
    elif action.tool == "click_text":
        perms.check_click(a.get("text"))
        if "double" in a and not isinstance(a["double"], bool):
            raise ValueError("double must be true or false")
    elif action.tool == "create_file":
        perms.resolve_file(a.get("path"))
        if a.get("text"):
            perms.check_text(a.get("text"))
    elif action.tool == "type_text":
        perms.check_text(a.get("text"))
    elif action.tool == "press_key":
        perms.check_key(a.get("key"))
    elif action.tool == "wait":
        secs = a.get("seconds")
        if not isinstance(secs, (int, float)) or not 0 < secs <= 5:
            raise ValueError("wait seconds must be between 0 and 5")
    elif action.tool == "answer":
        text = a.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("answer needs text")
        if len(text) > 1000:
            raise ValueError("answer is too long")
    elif action.tool == "complete":
        if "text" in a and not isinstance(a["text"], str):
            raise ValueError("complete text must be text")
    elif action.tool == "clarify":
        if not isinstance(a.get("question"), str):
            raise ValueError("clarify needs a question")
    return action

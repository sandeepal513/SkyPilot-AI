"""Windows UI Automation. COM pointers never leave the MTA worker."""
from concurrent.futures import ThreadPoolExecutor
import os
import sys

from tools.targets import Clarify, Control

if sys.platform == "win32":
    import comtypes
    from comtypes.client import CreateObject, GetModule

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="skypilot-uia")


def _hit(api, u, point):
    element = api.ElementFromPoint(u.tagPOINT(*point))
    walker = api.ControlViewWalker
    roles = {u.UIA_SplitButtonControlTypeId: "button", u.UIA_ButtonControlTypeId: "button", u.UIA_HyperlinkControlTypeId: "link",
             u.UIA_MenuItemControlTypeId: "menu", u.UIA_CheckBoxControlTypeId: "checkbox",
             u.UIA_ListItemControlTypeId: "item", u.UIA_TabItemControlTypeId: "tab",
             u.UIA_RadioButtonControlTypeId: "radio", u.UIA_EditControlTypeId: "field",
             u.UIA_TreeItemControlTypeId: "tree"}
    for _ in range(5):
        if not element:
            break
        if element.CurrentProcessId == os.getpid():
            raise Clarify("SkyPilot is covering the target. Move the command bar first.")
        role = roles.get(element.CurrentControlType)
        if role:
            rect = element.CurrentBoundingRectangle
            box = rect.left, rect.top, rect.right, rect.bottom
            if not (rect.left <= point[0] < rect.right and rect.top <= point[1] < rect.bottom):
                raise Clarify("The control moved. Please try again.")
            parent = walker.GetParentElement(element)
            identity = element.CurrentProcessId, tuple(element.GetRuntimeId())
            container = (parent.CurrentName or "") if parent else ""
            return Control(element.CurrentName or "", role, box, identity,
                           bool(element.CurrentIsEnabled and not element.CurrentIsOffscreen),
                           container), element
        if element.CurrentControlType in (u.UIA_WindowControlTypeId, u.UIA_DocumentControlTypeId):
            break
        element = walker.GetParentElement(element)
    return None, None


def _run(points, expected, double, stopped):
    comtypes.CoInitializeEx(0)
    try:
        return _access(points, expected, double, stopped)
    finally:
        comtypes.CoUninitialize()


def _access(points, expected, double, stopped):
    u = GetModule("UIAutomationCore.dll")
    api = CreateObject(u.CUIAutomation, interface=u.IUIAutomation)
    results = {}
    for point in points:
        info, element = _hit(api, u, point)
        if expected is None:
            results[point] = info
            continue
        if info != expected:
            raise Clarify("The control changed before activation. Please try again.")
        # Invoke on a list item represents its default action (often double-click).
        if double and info.role not in ("item", "tree"):
            return False
        if info.role in ("item", "tree", "tab", "radio") and not double:
            pattern, method = "SelectionItem", "Select"
        elif info.role == "checkbox":
            pattern, method = "Toggle", "Toggle"
        elif info.role == "field":
            if stopped():
                raise Clarify("Stopped before focusing the field.")
            element.SetFocus()
            return True
        else:
            pattern, method = "Invoke", "Invoke"
        raw = element.GetCurrentPattern(getattr(u, f"UIA_{pattern}PatternId"))
        if not raw:
            return False
        action = raw.QueryInterface(getattr(u, f"IUIAutomation{pattern}Pattern"))
        if stopped():
            raise Clarify("Stopped before activation.")
        getattr(action, method)()
        return True
    return results


def _call(points, expected=None, double=False, stopped=None):
    if sys.platform != "win32":
        return {}
    try:
        return _pool.submit(_run, points, expected, double, stopped).result()
    except Clarify:
        raise
    except Exception as exc:
        # Never repeat an invocation whose result is unknown.
        raise Clarify(f"Windows could not verify the control ({type(exc).__name__}). "
                      "Check the screen before retrying.") from exc


def inspect_points(points):
    return _call(points) if points else {}


def activate(target, double, stopped):
    if not target.control:
        return False
    return _call([target.region.point], target.control, double, stopped)

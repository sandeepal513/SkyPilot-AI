import json

from core.screen_analyst import ScreenAnalyst, parse_analysis


class FakeVisionClient:
    def __init__(self, reply):
        self.reply = reply
        self.calls = 0

    def analyse_image(self, image, prompt):
        self.calls += 1
        return self.reply


def fake_capture(digest):
    return lambda max_width: ("aGVsbG8=", digest)


def test_parses_json_reply():
    raw = 'Sure! {"active_app": "Notepad", "visible_apps": ["Notepad"], "dialog_open": false, "dialog_text": "", "summary": "Notepad is open."}'
    result = parse_analysis(raw)
    assert result["active_app"] == "Notepad" and result["summary"] == "Notepad is open."


def test_non_json_reply_falls_back_to_summary():
    assert parse_analysis("A blank desktop.")["summary"] == "A blank desktop."


def test_unchanged_screen_does_not_call_cloud_again():
    client = FakeVisionClient(json.dumps({"summary": "Desktop", "dialog_open": False}))
    analyst = ScreenAnalyst(client, 1280, capture=fake_capture("same"))
    first = analyst.analyse()
    second = analyst.analyse()
    assert first["changed"] is True and second["changed"] is False
    assert client.calls == 1


def test_changed_screen_is_sent_again():
    client = FakeVisionClient(json.dumps({"summary": "x"}))
    digests = iter(["a", "b"])
    analyst = ScreenAnalyst(client, 1280, capture=lambda w: ("img", next(digests)))
    analyst.analyse()
    analyst.analyse()
    assert client.calls == 2

from tools.inventory import make_entry, merge_entries, parse_store_apps


def test_merge_prefers_entry_with_launch_target():
    merged = merge_entries([
        make_entry("Notepad", "registry"),
        make_entry("notepad", "start_menu", "lnk", "C:/x.lnk"),
    ])
    assert len(merged) == 1 and merged[0]["target"] == "C:/x.lnk"


def test_parse_store_apps_handles_object_list_and_bad_input():
    assert parse_store_apps('{"Name":"Calculator","AppID":"Microsoft.Calc"}')[0]["launch"] == "uwp"
    assert len(parse_store_apps('[{"Name":"A","AppID":"1"},{"Name":"B","AppID":"2"}]')) == 2
    assert parse_store_apps("") == []

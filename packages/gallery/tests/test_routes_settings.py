"""Global settings: what the admin may change and what he may not.

Every key here has its own validation branch, and each branch exists because a
wrong value used to break the whole feed for everybody.  The tests walk the
branches — bad type, out of range, good value — and check that a refused save
changes nothing.
"""
import urllib.parse


def get(admin, path):
    code, data = admin.json(path)
    assert code == 200, data
    return data


def test_a_plain_user_cannot_read_or_write_settings(guest):
    _, other = guest
    for path in ("/api/admin/settings", "/api/admin/scan_config"):
        assert other.json(path)[0] == 403
        assert other.json(path, "POST", {"search_delay_ms": 500})[0] == 403


def test_funnel_kinds_are_a_list_of_known_codes(admin):
    for bad in ("nonsense", ["photo", "чепуха"]):
        code, data = admin.json("/api/admin/settings", "POST", {"funnel_kinds": bad})
        assert code == 400, data
    assert admin.json("/api/admin/settings", "POST", {"funnel_kinds": []})[0] == 400
    code, data = admin.json("/api/admin/settings", "POST",
                            {"funnel_kinds": "all,photo,hidden"})
    assert code == 200, data
    # «всё» съедает поштучные пункты, но не скрытые
    assert data["funnel_kinds"] == ["all", "hidden"]
    assert get(admin, "/api/admin/settings")["funnel_kinds"] == ["all", "hidden"]
    # обычному пользователю список приходит в /api/me
    assert get(admin, "/api/me")["funnel_kinds"] == ["all", "hidden"]
    admin.json("/api/admin/settings", "POST", {"funnel_kinds": ["all", "photo", "video"]})


def test_funnel_kinds_default_to_everything(admin):
    code, data = admin.json("/api/admin/settings", "POST", {"funnel_kinds": ["all"]})
    assert code == 200
    assert get(admin, "/api/me")["funnel_kinds"][0] == "all"


def test_docs_threshold_is_a_number_inside_its_range(admin):
    assert admin.json("/api/admin/settings", "POST",
                      {"docs_threshold": "много"})[0] == 400
    assert admin.json("/api/admin/settings", "POST", {"docs_threshold": 2})[0] == 400
    code, data = admin.json("/api/admin/settings", "POST", {"docs_threshold": 0.93})
    assert code == 200 and abs(data["docs_threshold"] - 0.93) < 1e-6
    assert data["docs_flagged"]["docs_threshold"] == 0.93
    assert abs(get(admin, "/api/admin/settings")["docs_threshold"] - 0.93) < 1e-6


def test_trash_threshold_lives_separately_from_the_documents_one(admin):
    assert admin.json("/api/admin/settings", "POST", {"doc_threshold": "x"})[0] == 400
    assert admin.json("/api/admin/settings", "POST",
                      {"doc_threshold": -3})[0] == 400
    code, data = admin.json("/api/admin/settings", "POST", {"doc_threshold": 0.88})
    assert code == 200
    assert data["docs_threshold"] == 0.88          # тот же ключ в ответе
    st = get(admin, "/api/admin/settings")
    assert st["trash_threshold"] == 0.88
    assert st["docs_threshold"] == 0.93            # не перетёрли


def test_flags_accept_words_and_bools(admin):
    code, data = admin.json("/api/admin/settings", "POST", {"hide_documents": "on"})
    assert code == 200 and data["hide_documents"] is True
    assert get(admin, "/api/admin/settings")["hide_documents"] is True
    admin.json("/api/admin/settings", "POST", {"hide_documents": False})
    assert get(admin, "/api/admin/settings")["hide_documents"] is False
    code, data = admin.json("/api/admin/settings", "POST", {"hide_junk": "1"})
    assert code == 200 and data["hide_junk"] is True
    admin.json("/api/admin/settings", "POST", {"hide_junk": 0})
    assert get(admin, "/api/admin/settings")["hide_junk"] is False


def test_an_empty_save_is_a_mistake_not_a_no_op(admin):
    code, data = admin.json("/api/admin/settings", "POST", {})
    assert code == 400 and "нечего" in data["error"]


def test_search_delay_is_refused_outside_the_range(admin):
    assert admin.json("/api/admin/settings", "POST",
                      {"search_delay_ms": "быстро"})[0] == 400
    assert admin.json("/api/admin/settings", "POST", {"search_delay_ms": 0})[0] == 400
    code, data = admin.json("/api/admin/settings", "POST", {"search_delay_ms": 450})
    assert code == 200 and data["search_delay_ms"] == 450
    assert get(admin, "/api/admin/settings")["search_delay_ms"] == 450


# ------------------------------------------------------------ scan plan ---

def test_scan_mode_is_one_of_three(admin):
    code, data = admin.json("/api/admin/scan_config", "POST", {"mode": "каждый день"})
    assert code == 400 and "mode" in data["error"]
    cfg = get(admin, "/api/admin/scan_config")
    assert cfg["mode"] in ("off", "interval", "daily")
    assert {"mode", "every", "at", "tz"} <= set(cfg)


def test_scan_interval_has_a_floor(admin):
    assert admin.json("/api/admin/scan_config", "POST",
                      {"every": "часто"})[0] == 400
    assert admin.json("/api/admin/scan_config", "POST", {"every": 60})[0] == 400
    code, _ = admin.json("/api/admin/scan_config", "POST",
                         {"mode": "interval", "every": 3600, "tz": 360})
    assert code == 200
    assert get(admin, "/api/admin/scan_config")["every"] == 3600


def test_scan_time_must_look_like_a_clock(admin):
    for bad in ("25:00", "7:00", "07:60", "скоро"):
        assert admin.json("/api/admin/scan_config", "POST", {"at": bad})[0] == 400
    code, data = admin.json("/api/admin/scan_config", "POST",
                            {"mode": "daily", "at": "04:30", "tz": 420})
    assert code == 200 and data["at"] == "04:30" and data["tz"] == 420


def test_the_timezone_offset_is_clamped(admin):
    admin.json("/api/admin/scan_config", "POST", {"at": "03:00", "tz": 99999})
    assert get(admin, "/api/admin/scan_config")["tz"] == 840
    admin.json("/api/admin/scan_config", "POST", {"at": "03:00", "tz": -99999})
    assert get(admin, "/api/admin/scan_config")["tz"] == -720
    admin.json("/api/admin/scan_config", "POST", {"at": "03:00", "tz": "не число"})
    assert get(admin, "/api/admin/scan_config")["tz"] == -720


def test_trash_schedule_has_its_own_block(admin):
    assert admin.json("/api/admin/scan_config", "POST",
                      {"trash": {"mode": "sometimes"}})[0] == 400
    assert admin.json("/api/admin/scan_config", "POST",
                      {"trash": {"every": "много"}})[0] == 400
    assert admin.json("/api/admin/scan_config", "POST",
                      {"trash": {"every": 10}})[0] == 400
    assert admin.json("/api/admin/scan_config", "POST",
                      {"trash": {"at": "24:00"}})[0] == 400
    assert admin.json("/api/admin/scan_config", "POST",
                      {"trash": {"days": "сто"}})[0] == 400
    assert admin.json("/api/admin/scan_config", "POST",
                      {"trash": {"days": 0}})[0] == 400
    code, data = admin.json("/api/admin/scan_config", "POST",
                            {"trash": {"mode": "daily", "every": 0,
                                       "at": "05:15", "days": 14}})
    assert code == 200, data


def test_off_mode_keeps_the_rest_of_the_plan(admin):
    admin.json("/api/admin/scan_config", "POST",
               {"mode": "daily", "at": "02:00", "every": 7200})
    code, data = admin.json("/api/admin/scan_config", "POST", {"mode": "off"})
    assert code == 200 and data["mode"] == "off"
    assert data["at"] == "02:00" and data["every"] == 7200


def test_image_routes_do_not_serve_files_outside_the_roots(anon):
    """Мусор в пути не должен открывать файловую систему."""
    code, _ = anon.json("/img/thumb/?p=" + urllib.parse.quote("/etc/passwd"))
    assert code in (403, 404)

"""Settings-driven SQL: funnels, thresholds, hidden-photo conditions."""

from gallery import runtime as rt
from gallery import textutil as tx
from gallery import settings_store as st
from gallery import rights as rg

SWITCHES = ("TRASH_FLAG", "DOCS_THR", "JUNK_FLAG", "DOCS_FLAG")


def reset(app):
    """Drop the 30-second setting caches after changing a value in the test."""
    for name in SWITCHES:
        state = getattr(app, name, None)
        if isinstance(state, dict):
            for key in state:
                state[key] = 0.0 if key == "ts" else None


def set_value(app, conn, key, value):
    st.set_setting(conn, key, value)
    reset(app)


# --------------------------------------------------------------- funnel kinds
def test_funnel_defaults_to_everything(app, conn):
    assert st.funnel_kinds(conn) == ["all"]


def test_funnel_keeps_only_known_codes(app, conn):
    set_value(app, conn, "funnel_kinds", "photo, video ,bogus")
    assert st.funnel_kinds(conn) == ["photo", "video"]


def test_funnel_with_nothing_valid_falls_back_to_all(app, conn):
    # Настройка не должна оставить человека без единого пункта воронки.
    set_value(app, conn, "funnel_kinds", "мусор")
    assert st.funnel_kinds(conn) == ["all"]


def test_funnel_deduplicates(app, conn):
    set_value(app, conn, "funnel_kinds", "photo,photo,fav")
    assert st.funnel_kinds(conn) == ["photo", "fav"]


# ------------------------------------------------------------- search delay
def test_search_delay_default(app, conn):
    assert st.search_delay_ms(conn) == st.DEFAULT_SEARCH_DELAY_MS


def test_search_delay_is_clamped(app, conn):
    set_value(app, conn, "search_delay_ms", "50")
    assert st.search_delay_ms(conn) == st.SEARCH_DELAY_MIN
    set_value(app, conn, "search_delay_ms", "99999")
    assert st.search_delay_ms(conn) == st.SEARCH_DELAY_MAX


def test_search_delay_survives_garbage(app, conn):
    set_value(app, conn, "search_delay_ms", "быстро")
    assert st.search_delay_ms(conn) == st.DEFAULT_SEARCH_DELAY_MS


# ---------------------------------------------------------------- thresholds
def test_doc_threshold_default_and_clamp(app, conn):
    assert st.doc_threshold() == st.DOC_THRESHOLD_DEFAULT
    set_value(app, conn, "doc_threshold", "5")
    assert st.doc_threshold() == st.DOC_THRESHOLD_MAX
    set_value(app, conn, "doc_threshold", "-9")
    assert st.doc_threshold() == st.DOC_THRESHOLD_MIN


def test_docs_threshold_is_a_separate_knob(app, conn):
    # Документы и «мусор» -- две модели и две настройки, не одна.
    assert st.docs_threshold() == st.DOC_THRESHOLD
    set_value(app, conn, "docs_threshold", "0.5")
    assert st.docs_threshold() == 0.5
    assert st.doc_threshold() == st.DOC_THRESHOLD_DEFAULT


# ------------------------------------------------------------------- switches
def test_junk_hidden_defaults_on(app, conn):
    assert st.junk_hidden() is True
    set_value(app, conn, "hide_junk", "0")
    assert st.junk_hidden() is False


def test_docs_hidden_defaults_off(app, conn):
    assert st.docs_hidden() is False
    set_value(app, conn, "hide_documents", "yes")
    assert st.docs_hidden() is True


def test_hide_cond_only_manual_label_when_both_switches_are_off(app, conn):
    set_value(app, conn, "hide_junk", "0")
    set_value(app, conn, "hide_documents", "0")
    cond, params = st.hide_cond()
    assert "doc_label" in cond
    assert "doc_flags" not in cond and "trash_flags" not in cond
    assert params == []


def test_hide_cond_adds_both_models_with_their_own_thresholds(app, conn):
    set_value(app, conn, "hide_junk", "1")
    set_value(app, conn, "hide_documents", "1")
    set_value(app, conn, "doc_threshold", "0.7")
    set_value(app, conn, "docs_threshold", "0.9")
    cond, params = st.hide_cond()
    assert "doc_flags" in cond and "trash_flags" in cond
    assert params == [0.9, 0.7]


def test_hide_cond_keeps_the_manual_keep_mark(app, conn):
    # label 0 -- «не скрывать никогда», он должен стоять в обеих ветках.
    set_value(app, conn, "hide_junk", "1")
    set_value(app, conn, "hide_documents", "1")
    cond, _ = st.hide_cond("p.id")
    assert cond.count("p.id NOT IN (SELECT photo_id FROM doc_label WHERE label = 0)") == 2
    assert "p.id IN (SELECT photo_id FROM doc_label WHERE label = 1)" in cond


def test_doc_sql_keeps_the_manual_label_with_switches_off(app, conn):
    # Модели выключены, но ручная отметка «скрыть» всё равно работает.
    set_value(app, conn, "hide_junk", "0")
    set_value(app, conn, "hide_documents", "0")
    sql, params = st.doc_sql()
    assert sql.startswith("NOT (") and "doc_label" in sql
    assert "doc_flags" not in sql and "trash_flags" not in sql
    assert params == []


def test_doc_sql_negates_the_condition(app, conn):
    set_value(app, conn, "hide_junk", "1")
    sql, params = st.doc_sql()
    assert sql.startswith("NOT (")
    assert params == [st.DOC_THRESHOLD_DEFAULT]


# -------------------------------------------------------------- visibility sql
def test_visible_sql_for_admin_covers_every_root(app, admin_user):
    clause, params = rg.visible_sql(admin_user)
    assert clause.count("path LIKE") == len(rt.ROOTS)
    assert len(params) == 2 * len(rt.ROOTS)     # LIKE + точное совпадение корня


def test_visible_sql_for_a_user_with_roots(app, user):
    clause, params = rg.visible_sql(user)
    assert "path LIKE" in clause and "NOT (" not in clause
    assert params[0] == tx.like_prefix(app.os.path.realpath(user["roots"][0])) + "/%"


def test_visible_sql_subtracts_denied_folders(app, user):
    user["deny"] = [app.os.path.join(user["roots"][0], "2024")]
    clause, params = rg.visible_sql(user)
    assert " AND NOT (" in clause
    assert app.os.path.realpath(user["deny"][0]) in params


def test_visible_sql_for_albums_only_user(app, user):
    user["albums_only"] = True
    clause, params = rg.visible_sql(user)
    assert "album_photos" in clause
    assert params[:2] == [user["id"], user["id"]]
    # Корни закрыты целиком: остаётся только своя папка выгрузок с телефона.
    assert clause.count("path LIKE") == 1
    assert len(params) == 3


def test_visible_sql_albums_only_with_phone_folder(app, user):
    user["albums_only"] = True
    user["phone_upload"] = True
    clause, params = rg.visible_sql(user)
    assert " OR path LIKE ?" in clause
    assert len(params) == 3


def test_visible_sql_without_roots_and_without_albums(app, user):
    user["roots"] = []
    assert rg.visible_sql(user) == (None, None)


def test_access_sql_adds_the_hidden_filter(app, conn, user):
    set_value(app, conn, "hide_junk", "1")
    clause, params = rg.access_sql(user)
    assert " AND NOT (" in clause
    assert params[-1] == st.DOC_THRESHOLD_DEFAULT


def test_access_sql_passes_none_through(app, user):
    user["roots"] = []
    assert rg.access_sql(user) == (None, [])

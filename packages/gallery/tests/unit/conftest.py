"""Unit-test bootstrap: import the server module in-process, on throwaway data.

The integration tests in ``tests/`` boot a real HTTP server; these tests need the
opposite: many small calls per second against pure helpers, SQL builders and
permission checks.  Both styles share one rule -- never touch the live database.
"""
import os
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))          # packages/gallery
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

TMP = tempfile.mkdtemp(prefix="gallery-unit-")
PHOTOS = os.path.join(TMP, "photos")
ADMIN_ROOT = os.path.join(PHOTOS, "vova")
OTHER_ROOT = os.path.join(PHOTOS, "ksusha")
os.makedirs(os.path.join(ADMIN_ROOT, "sub"), exist_ok=True)
os.makedirs(os.path.join(OTHER_ROOT, "2024", "05"), exist_ok=True)

# The module is imported once, so every path it derives from the environment has
# to be redirected before the import below.
os.environ.update({
    "PHOTO_DB": os.path.join(TMP, "gallery.db"),
    "PHOTO_CACHE": os.path.join(TMP, "cache"),
    "PHOTO_TRASH": os.path.join(TMP, "trash"),
    "APP_DIR": os.path.join(TMP, "mobile"),
    "GUEST_TMP": os.path.join(TMP, "guest_tmp"),
    "UPLOAD_TMP": os.path.join(TMP, "upload_tmp"),
    "PHOTO_ROOTS": "%s:%s" % (ADMIN_ROOT, OTHER_ROOT),
    "SEARCH_URL": "",
    "SCAN_ON_START": "0",
    "POSTER_WARM": "0",
    "PROXY_WARM": "0",
    "FRAME_WARM": "0",
})

from gallery import app as gapp                      # noqa: E402

gapp.init_db()


def make_user(**kw):
    """A plain user dict as the server sees it after ``/api/me``."""
    u = {
        "id": 2, "username": "ksusha", "is_admin": False,
        "roots": [OTHER_ROOT], "deny": [], "can_hide": False, "can_delete": False,
        "albums_only": False, "phone_upload": False,
    }
    u.update(kw)
    return u


@pytest.fixture(scope="session")
def app():
    return gapp


@pytest.fixture(scope="session")
def admin_user():
    return make_user(id=1, username="vova", is_admin=True, roots=[ADMIN_ROOT],
                     can_hide=True, can_delete=True)


@pytest.fixture
def user():
    return make_user()


@pytest.fixture
def conn(app):
    c = app.db()
    try:
        yield c
    finally:
        c.close()


_SWITCHES = ("TRASH_FLAG", "DOCS_THR", "JUNK_FLAG", "DOCS_FLAG")


@pytest.fixture(autouse=True)
def clean(app):
    """The settings switches cache for 30 s in module globals -- reset them."""
    for name in _SWITCHES:
        state = getattr(app, name, None)
        if isinstance(state, dict):
            for key in state:
                state[key] = 0.0 if key == "ts" else None
    with app.db() as c:
        for table in ("settings", "doc_label", "doc_flags", "trash_flags"):
            c.execute("DELETE FROM " + table)
        c.commit()
    yield

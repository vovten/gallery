"""Permissions: roots, deny lists, personal folders, SQL visibility."""

from gallery import runtime as rt
from gallery import textutil as tx
from gallery import rights as rg
import os


def test_user_roots_are_intersected_with_real_roots(app, admin_user):
    assert rg.user_roots(admin_user) == list(rt.ROOTS)
    assert rg.user_roots(None) == []


def test_user_roots_drop_paths_outside_the_mounts(app, user):
    # An admin who typed /etc by mistake must not open /etc.
    user["roots"] = [user["roots"][0], "/etc", "/tmp"]
    assert rg.user_roots(user) == [user["roots"][0]]


def test_denied_path_covers_the_folder_and_its_children(app, user, conn):
    denied = os.path.join(user["roots"][0], "2024", "05")
    user["deny"] = [denied]
    assert rg.denied_path(denied, user)
    assert rg.denied_path(os.path.join(denied, "k0.jpg"), user)
    assert not rg.denied_path(os.path.join(user["roots"][0], "other.jpg"), user)
    assert not rg.denied_path("", user)


def test_personal_dir_is_the_folder_above_phone(app, user):
    base = app.uploads._base_dir(user)
    assert base.endswith("/phone")
    assert rg.personal_dir(user) == os.path.dirname(base)
    assert rg.personal_dir(None) == ""


def test_in_personal(app, user):
    personal = rg.personal_dir(user)
    assert rg.in_personal(os.path.join(personal, "phone", "a.jpg"), user)
    assert not rg.in_personal(os.path.join(personal + "x", "a.jpg"), user)
    assert not rg.in_personal("", user)
    assert not rg.in_personal("/tmp/a.jpg", None)


def test_own_upload_base_matches_the_uploader(app, user):
    # Счётчик и содержимое папки обязаны считаться одинаково.
    assert rg.own_upload_base(user) == app.uploads._base_dir(user)
    assert rg.own_upload_base(None) == ""


def test_folder_roots_add_the_phone_folder_for_albums_only(app, user):
    user["albums_only"] = True
    user["phone_upload"] = True
    user["roots"] = []
    assert rg.folder_roots(user) == [app.uploads._base_dir(user)]


def test_can_hide_and_can_delete(app, user):
    assert not rg.can_hide(user) and not rg.can_delete(user)
    user["can_hide"] = True
    assert rg.can_hide(user) and not rg.can_delete(user)
    assert not rg.can_hide(None)


def test_admin_can_always(app, admin_user):
    assert rg.can_hide(admin_user) and rg.can_delete(admin_user)
    assert rg.media_rights(admin_user, "/anything.jpg") == (True, True)


def test_media_rights_grant_own_folder(app, user):
    # В своём каталоге право есть всегда, иначе человек не уберёт свой снимок.
    own = os.path.join(rg.personal_dir(user), "phone", "a.jpg")
    assert rg.media_rights(user, own) == (True, True)
    assert rg.media_rights(user, "/elsewhere/a.jpg") == (False, False)
    user["can_hide"] = True
    assert rg.media_rights(user, "/elsewhere/a.jpg") == (True, False)


def test_media_rights_without_a_user(app):
    assert rg.media_rights(None, "/x.jpg") == (False, False)


def test_valid_root_path(app):
    root = rt.ROOTS[0]
    assert rg.valid_root_path(root)
    assert rg.valid_root_path(os.path.join(root, "sub"))
    assert not rg.valid_root_path(root + "x")
    assert not rg.valid_root_path("")
    assert not rg.valid_root_path(None)
    assert not rg.valid_root_path("/etc")


def test_valid_root_path_rejects_dot_dot(app):
    """`корень/../чужое` формально начинается с корня — раньше это пролетало."""
    root = rt.ROOTS[0]
    assert not rg.valid_root_path(os.path.join(root, "..", "чужое", "a.jpg"))
    assert not rg.valid_root_path(root + "/sub/../../elsewhere/a.jpg")
    # А обычная точка внутри имени папки — не повод отказывать.
    assert rg.valid_root_path(os.path.join(root, "sub", "..фото", "a.jpg"))


def test_safe_path_resolves_and_confines(app):
    root = rt.ROOTS[0]
    assert tx.safe_path(os.path.join(root, "sub")) == os.path.realpath(
        os.path.join(root, "sub"))
    assert tx.safe_path("/etc/passwd") is None
    # Выход через «..» тоже не проходит: сверяем уже разрешённый путь.
    assert tx.safe_path(os.path.join(root, "..", "..", "etc")) is None


def test_allowed_path_respects_deny_list(app, user):
    denied = os.path.join(user["roots"][0], "2024")
    inside = os.path.join(denied, "05", "k0.jpg")
    assert rg.allowed_path(inside, user)
    user["deny"] = [denied]
    assert not rg.allowed_path(inside, user)


def test_allowed_path_for_albums_only_user(app, user):
    # «Только альбомы»: чужие корни закрыты, своя папка телефона -- открыта.
    user["albums_only"] = True
    user["phone_upload"] = True
    own = app.uploads._base_dir(user)
    assert rg.allowed_path(own, user)
    assert not rg.allowed_path(os.path.join(user["roots"][0], "2024", "05", "k0.jpg"), user)


def test_parse_ids_normalises_the_body(app):
    assert rg.parse_ids({"ids": [1, "2", 3]}) == ([1, 2, 3], None)
    assert rg.parse_ids({"id": 7}) == ([7], None)
    assert rg.parse_ids({"ids": ["x", 5]}) == ([5], None)      # мусор пропускаем
    assert rg.parse_ids({"ids": []}) == ([], None)


def test_parse_ids_rejects_broken_bodies(app):
    assert rg.parse_ids([]) == (None, "нужен JSON")
    assert rg.parse_ids({"ids": "1,2"}) == (None, "нужен список ids")
    assert rg.parse_ids({}) == (None, "нужен список ids")


def test_parse_ids_caps_the_batch(app):
    ids, err = rg.parse_ids({"ids": list(range(900))})
    assert err is None and len(ids) == 500

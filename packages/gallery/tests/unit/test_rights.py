"""Permissions: roots, deny lists, personal folders, SQL visibility."""
import os

import pytest


def test_user_roots_are_intersected_with_real_roots(app, admin_user):
    assert app.user_roots(admin_user) == list(app.ROOTS)
    assert app.user_roots(None) == []


def test_user_roots_drop_paths_outside_the_mounts(app, user):
    # An admin who typed /etc by mistake must not open /etc.
    user["roots"] = [user["roots"][0], "/etc", "/tmp"]
    assert app.user_roots(user) == [user["roots"][0]]


def test_denied_path_covers_the_folder_and_its_children(app, user, conn):
    denied = os.path.join(user["roots"][0], "2024", "05")
    user["deny"] = [denied]
    assert app.denied_path(denied, user)
    assert app.denied_path(os.path.join(denied, "k0.jpg"), user)
    assert not app.denied_path(os.path.join(user["roots"][0], "other.jpg"), user)
    assert not app.denied_path("", user)


def test_personal_dir_is_the_folder_above_phone(app, user):
    base = app.uploads._base_dir(user)
    assert base.endswith("/phone")
    assert app.personal_dir(user) == os.path.dirname(base)
    assert app.personal_dir(None) == ""


def test_in_personal(app, user):
    personal = app.personal_dir(user)
    assert app.in_personal(os.path.join(personal, "phone", "a.jpg"), user)
    assert not app.in_personal(os.path.join(personal + "x", "a.jpg"), user)
    assert not app.in_personal("", user)
    assert not app.in_personal("/tmp/a.jpg", None)


def test_own_upload_base_matches_the_uploader(app, user):
    # Счётчик и содержимое папки обязаны считаться одинаково.
    assert app.own_upload_base(user) == app.uploads._base_dir(user)
    assert app.own_upload_base(None) == ""


def test_folder_roots_add_the_phone_folder_for_albums_only(app, user):
    user["albums_only"] = True
    user["phone_upload"] = True
    user["roots"] = []
    assert app.folder_roots(user) == [app.uploads._base_dir(user)]


def test_can_hide_and_can_delete(app, user):
    assert not app.can_hide(user) and not app.can_delete(user)
    user["can_hide"] = True
    assert app.can_hide(user) and not app.can_delete(user)
    assert not app.can_hide(None)


def test_admin_can_always(app, admin_user):
    assert app.can_hide(admin_user) and app.can_delete(admin_user)
    assert app.media_rights(admin_user, "/anything.jpg") == (True, True)


def test_media_rights_grant_own_folder(app, user):
    # В своём каталоге право есть всегда, иначе человек не уберёт свой снимок.
    own = os.path.join(app.personal_dir(user), "phone", "a.jpg")
    assert app.media_rights(user, own) == (True, True)
    assert app.media_rights(user, "/elsewhere/a.jpg") == (False, False)
    user["can_hide"] = True
    assert app.media_rights(user, "/elsewhere/a.jpg") == (True, False)


def test_media_rights_without_a_user(app):
    assert app.media_rights(None, "/x.jpg") == (False, False)


def test_valid_root_path(app):
    root = app.ROOTS[0]
    assert app.valid_root_path(root)
    assert app.valid_root_path(os.path.join(root, "sub"))
    assert not app.valid_root_path(root + "x")
    assert not app.valid_root_path("")
    assert not app.valid_root_path(None)
    assert not app.valid_root_path("/etc")


def test_safe_path_resolves_and_confines(app):
    root = app.ROOTS[0]
    assert app.safe_path(os.path.join(root, "sub")) == os.path.realpath(
        os.path.join(root, "sub"))
    assert app.safe_path("/etc/passwd") is None
    # Выход через «..» тоже не проходит: сверяем уже разрешённый путь.
    assert app.safe_path(os.path.join(root, "..", "..", "etc")) is None


def test_allowed_path_respects_deny_list(app, user):
    denied = os.path.join(user["roots"][0], "2024")
    inside = os.path.join(denied, "05", "k0.jpg")
    assert app.allowed_path(inside, user)
    user["deny"] = [denied]
    assert not app.allowed_path(inside, user)


def test_allowed_path_for_albums_only_user(app, user):
    # «Только альбомы»: чужие корни закрыты, своя папка телефона -- открыта.
    user["albums_only"] = True
    user["phone_upload"] = True
    own = app.uploads._base_dir(user)
    assert app.allowed_path(own, user)
    assert not app.allowed_path(os.path.join(user["roots"][0], "2024", "05", "k0.jpg"), user)


def test_parse_ids_normalises_the_body(app):
    assert app.parse_ids({"ids": [1, "2", 3]}) == ([1, 2, 3], None)
    assert app.parse_ids({"id": 7}) == ([7], None)
    assert app.parse_ids({"ids": ["x", 5]}) == ([5], None)      # мусор пропускаем
    assert app.parse_ids({"ids": []}) == ([], None)


def test_parse_ids_rejects_broken_bodies(app):
    assert app.parse_ids([]) == (None, "нужен JSON")
    assert app.parse_ids({"ids": "1,2"}) == (None, "нужен список ids")
    assert app.parse_ids({}) == (None, "нужен список ids")


def test_parse_ids_caps_the_batch(app):
    ids, err = app.parse_ids({"ids": list(range(900))})
    assert err is None and len(ids) == 500

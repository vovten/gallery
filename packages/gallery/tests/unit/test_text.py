"""Text normalisation: the comparison keys used by search and by names."""


def test_fold_keeps_only_letters_and_digits(app):
    assert app.fold("Вова.JPG") == "воваjpg"
    assert app.fold("IMG_2020_ВОВА.JPG") == "img2020воваjpg"
    assert app.fold("  ") == ""
    assert app.fold(None) == ""


def test_fold_is_case_insensitive_for_cyrillic(app):
    # SQLite's LIKE only folds ASCII, which is why the server folds both sides.
    assert app.fold("ВОВА") == app.fold("вова")


def test_fold2_treats_yo_as_ye(app):
    assert app.fold2("тёща") == app.fold2("теща") == "теща"
    assert app.fold2("Серёжа") == "сережа"
    # A two-word name is glued together -- that is why names are split into words.
    assert app.fold2("Селюнин Юра") == "селюнинюра"


def test_like_prefix_escapes_sql_wildcards(app):
    assert app.like_prefix("100%_real\\path") == "100\\%\\_real\\\\path"


def test_notes_match_requires_every_word(app):
    sql, params = app.notes_match_sql("дача яблоки")
    assert sql.startswith("id IN (SELECT photo_id FROM photo_notes")
    # У длинного слова есть ещё и основа без последней буквы.
    assert params == ["%дача%", "%яблоки%", "%яблок%"]


def test_notes_match_drops_short_words(app):
    # "на" and "в" are noise: two-letter words are ignored.
    assert app.notes_match_sql("на даче")[1] == ["%даче%"]


def test_notes_match_adds_a_stem_for_long_words(app):
    # Five letters or more also match without the last letter: "даче" -> "дач".
    sql, params = app.notes_match_sql("яблоки")
    assert params == ["%яблоки%", "%яблок%"]
    assert sql.count("text_fold LIKE") == 2


def test_notes_match_without_usable_words(app):
    assert app.notes_match_sql("") == (None, [])
    assert app.notes_match_sql("в на") == (None, [])


def test_notes_match_collapses_yo(app):
    assert app.notes_match_sql("ёлка")[1][0] == "%елка%"


def test_human_size(app):
    assert app.human_size(0) == "0 B"
    assert app.human_size(512) == "512 B"
    assert app.human_size(1536) == "1.5 KB"
    assert app.human_size(5 * 1024 ** 2) == "5.0 MB"
    assert app.human_size(2 * 1024 ** 3) == "2.0 GB"

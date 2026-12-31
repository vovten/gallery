"""Name forms: cases, possessives, nicknames, birthday words."""


def test_case_forms_for_a_feminine_name(app):
    forms = app._case_forms("вова")
    # «вова» -> «вовы», а не «воваы»: окончание заменяет последнюю букву.
    assert {"вовы", "вове", "вову"} <= forms
    assert "воваы" not in forms


def test_case_forms_after_a_hissing_sound(app):
    # После шипящих в родительном «и», а в творительном «ей».
    forms = app._case_forms("тёща")
    assert {"тёщи", "тёщей"} <= forms


def test_case_forms_skips_short_and_uninflected_words(app):
    assert app._case_forms("ю") == set()
    assert app._case_forms("натали") == set()


def test_case_forms_for_masculine_endings(app):
    assert "сергея" in app._case_forms("сергей")
    # Твёрдая основа склоняется по общему правилу: «павел» -> «павела».
    assert {"павела", "павелу"} <= app._case_forms("павел")


def test_possessives(app):
    forms = app._possessives("вова")
    assert {"вовин", "вовина", "вовины"} <= forms
    # От согласной притяжательное не строим: угадывать нечего.
    assert app._possessives("сергей") == set()
    assert app._possessives("мама") >= {"мамин"}


def test_is_birthday_query(app):
    assert app.is_birthday_query(["день", "рождения"])
    assert app.is_birthday_query(["днюха"])
    assert app.is_birthday_query(["birthday"])
    assert not app.is_birthday_query(["море", "2019"])


def test_name_forms_glue_dictionary_nicknames(app):
    forms = app.name_forms("Вова")
    assert "вова" in forms
    assert "владимир" in forms          # из словаря групп имён
    assert "вовин" in forms             # притяжательное
    assert app.name_forms("") == set()


def test_name_forms_collapse_yo(app):
    assert app.name_forms("Серёжа") == app.name_forms("Сережа")


def test_name_words_split_a_two_part_alias(app):
    assert app._name_words("Селюнин Юра") == ["Селюнин", "Юра"]


def test_name_words_ignore_prose_and_noise(app):
    # Три слова -- уже описание, а не человек.
    assert app._name_words("Света с работы") == []
    assert app._name_words("фото") == []
    assert app._name_words("") == []

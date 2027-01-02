"""Name forms: cases, possessives, nicknames, birthday words."""

from gallery import names as nm


def test_case_forms_for_a_feminine_name(app):
    forms = nm._case_forms("вова")
    # «вова» -> «вовы», а не «воваы»: окончание заменяет последнюю букву.
    assert {"вовы", "вове", "вову"} <= forms
    assert "воваы" not in forms


def test_case_forms_after_a_hissing_sound(app):
    # После шипящих в родительном «и», а в творительном «ей».
    forms = nm._case_forms("тёща")
    assert {"тёщи", "тёщей"} <= forms


def test_case_forms_skips_short_and_uninflected_words(app):
    assert nm._case_forms("ю") == set()
    assert nm._case_forms("натали") == set()


def test_case_forms_for_masculine_endings(app):
    assert "сергея" in nm._case_forms("сергей")
    # Твёрдая основа склоняется по общему правилу: «павел» -> «павела».
    assert {"павела", "павелу"} <= nm._case_forms("павел")


def test_possessives(app):
    forms = nm._possessives("вова")
    assert {"вовин", "вовина", "вовины"} <= forms
    # От согласной притяжательное не строим: угадывать нечего.
    assert nm._possessives("сергей") == set()
    assert nm._possessives("мама") >= {"мамин"}


def test_is_birthday_query(app):
    assert nm.is_birthday_query(["день", "рождения"])
    assert nm.is_birthday_query(["днюха"])
    assert nm.is_birthday_query(["birthday"])
    assert not nm.is_birthday_query(["море", "2019"])


def test_name_forms_glue_dictionary_nicknames(app):
    forms = nm.name_forms("Вова")
    assert "вова" in forms
    assert "владимир" in forms          # из словаря групп имён
    assert "вовин" in forms             # притяжательное
    assert nm.name_forms("") == set()


def test_name_forms_collapse_yo(app):
    assert nm.name_forms("Серёжа") == nm.name_forms("Сережа")


def test_name_words_split_a_two_part_alias(app):
    assert nm._name_words("Селюнин Юра") == ["Селюнин", "Юра"]


def test_name_words_ignore_prose_and_noise(app):
    # Три слова -- уже описание, а не человек.
    assert nm._name_words("Света с работы") == []
    assert nm._name_words("фото") == []
    assert nm._name_words("") == []

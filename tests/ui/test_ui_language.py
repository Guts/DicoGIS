#! python3  # noqa: E265

"""Language of the GUI at opening (dicogis/ui/ui_language.py)."""

# standard
from collections.abc import Callable

# 3rd party
import pytest

# project
from dicogis.ui import ui_language
from dicogis.ui.ui_language import (
    UI_LANGUAGE_ENV_VAR,
    startup_language,
    supported_language,
)


@pytest.fixture
def system_locale(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Set the locale of the system seen by startup_language()."""

    class FakeLocale:
        name_value = "C"

        @classmethod
        def system(cls) -> "FakeLocale":
            return cls()

        def name(self) -> str:
            return self.name_value

    monkeypatch.setattr(ui_language, "QLocale", FakeLocale)
    monkeypatch.delenv(UI_LANGUAGE_ENV_VAR, raising=False)

    def _set(name: str) -> None:
        FakeLocale.name_value = name

    return _set


@pytest.fixture
def qgis_locale(monkeypatch: pytest.MonkeyPatch) -> Callable[[str | None], None]:
    """Set the locale of QGIS seen by startup_language(), None outside QGIS."""
    value: list[str | None] = [None]
    monkeypatch.setattr(ui_language, "qgis_locale", lambda: value[0])

    def _set(name: str | None) -> None:
        value[0] = name

    return _set


@pytest.mark.parametrize(
    ("locale_name", "expected"),
    [
        ("fr_FR", "FR"),
        ("fr-CA", "FR"),
        ("es", "ES"),
        ("EN", "EN"),
        ("de_DE", None),
        ("C", None),
        ("", None),
        (None, None),
    ],
)
def test_supported_language(locale_name: str | None, expected: str | None):
    assert supported_language(locale_name) == expected


def test_qgis_language_wins_over_saved(system_locale, qgis_locale):
    system_locale("en_US")
    qgis_locale("fr_FR")
    assert startup_language(saved_language="ES") == "FR"


def test_unavailable_qgis_language_falls_back_to_saved(system_locale, qgis_locale):
    qgis_locale("de_DE")
    assert startup_language(saved_language="ES") == "ES"


def test_standalone_saved_language(system_locale, qgis_locale):
    system_locale("fr_FR")
    assert startup_language(saved_language="ES") == "ES"


def test_standalone_first_use_follows_system(system_locale, qgis_locale):
    system_locale("es_ES")
    assert startup_language() == "ES"


def test_default_is_english(system_locale, qgis_locale):
    system_locale("de_DE")
    assert startup_language() == "EN"


def test_environment_variable_wins(system_locale, qgis_locale, monkeypatch):
    qgis_locale("fr_FR")
    monkeypatch.setenv(UI_LANGUAGE_ENV_VAR, "es")
    assert startup_language(saved_language="EN") == "ES"


def test_unavailable_environment_value_ignored(system_locale, qgis_locale, monkeypatch):
    qgis_locale("fr_FR")
    monkeypatch.setenv(UI_LANGUAGE_ENV_VAR, "de")
    assert startup_language() == "FR"

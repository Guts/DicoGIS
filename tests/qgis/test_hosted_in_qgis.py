#! python3  # noqa: E265

"""
DicoGIS hosted by a running QGIS, as the QGIS plugin does: it must leave the state
of the process as QGIS set it.

Usage from the repo root folder, in a Python environment with QGIS:
    pytest tests/qgis
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# standard library
import locale
from pathlib import Path

# 3rd party
import pytest
from osgeo import gdal, ogr

# package
from dicogis.georeaders.read_vector_flat_dataset import ReadVectorFlatDataset
from dicogis.utils.qgis_runtime import qgis_application_is_running


# #############################################################################
# ########## Tests #################
# ##################################


def test_qgis_is_detected():
    assert qgis_application_is_running()


def test_qt_is_reached_through_qgis():
    from dicogis.ui.qt_compat import QT_API

    assert QT_API == "qgis"


def test_reading_leaves_gdal_as_qgis_set_it(tmp_path: Path):
    """The readers switch the exceptions mode of GDAL for the time of a read."""
    geojson = tmp_path / "point.geojson"
    geojson.write_text(
        '{"type": "FeatureCollection", "features": [{"type": "Feature", '
        '"properties": {"name": "a"}, '
        '"geometry": {"type": "Point", "coordinates": [2.35, 48.85]}}]}',
        encoding="utf-8",
    )
    modes_before = (gdal.GetUseExceptions(), ogr.GetUseExceptions())

    metadataset = ReadVectorFlatDataset().infos_dataset(source_path=geojson)

    assert metadataset.features_objects_count == 1
    assert (gdal.GetUseExceptions(), ogr.GetUseExceptions()) == modes_before


def test_window_leaves_qgis_as_it_was(qtbot, monkeypatch: pytest.MonkeyPatch):
    """Opened in French then closed, the window leaves the locale of the process and
    the translators of QGIS as they were, and notifies through its signal only."""
    from dicogis.ui.mw_dicogis import DicoGIS
    from dicogis.ui.qt_compat.QtWidgets import QApplication

    notified = []
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.send_system_notify",
        lambda **kwargs: notified.append(kwargs),
    )
    locale_before = locale.setlocale(locale.LC_ALL)

    window = DicoGIS()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "_open_output", lambda: None)
    monkeypatch.setattr(window, "_prefill_publish_input_folder", lambda: None)
    window.set_selected_language("FR")
    window.retranslate_ui()
    translator = window._qt_translator
    with qtbot.waitSignal(window.run_finished):
        window._on_files_processing_finished(total_files=1)
    window.close()

    assert locale.setlocale(locale.LC_ALL) == locale_before
    assert window._qt_base_translator is None
    assert translator is None or not QApplication.instance().removeTranslator(
        translator
    )
    assert notified == []


def test_window_speaks_the_language_of_qgis(
    qtbot, monkeypatch: pytest.MonkeyPatch, isolated_user_settings: Path
):
    """The window opens in the language of QGIS, whatever options.ini saved."""
    from qgis.core import QgsSettings

    from dicogis.ui.mw_dicogis import DicoGIS

    monkeypatch.delenv("DICOGIS_UI_LANGUAGE", raising=False)
    isolated_user_settings.parent.mkdir(parents=True, exist_ok=True)
    isolated_user_settings.write_text("[basics]\ndef_codelang = EN\n", encoding="utf-8")
    settings = QgsSettings()
    previous = (
        settings.value("locale/userLocale"),
        settings.value("locale/overrideFlag"),
    )
    settings.setValue("locale/userLocale", "es_ES")
    settings.setValue("locale/overrideFlag", True)
    try:
        window = DicoGIS()
        qtbot.addWidget(window)
        assert window.get_selected_language() == "ES"
        window.close()
    finally:
        for key, value in zip(
            ("locale/userLocale", "locale/overrideFlag"), previous, strict=True
        ):
            if value is None:
                settings.remove(key)
            else:
                settings.setValue(key, value)

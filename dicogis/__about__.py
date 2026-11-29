#! python3  # noqa: E265

"""
Metadata about the package to easily retrieve informations about it.

See: https://packaging.python.org/guides/single-sourcing-package-version/
"""

# standard lib
from datetime import date
from importlib import metadata
from pathlib import Path


__all__ = [
    "__author__",
    "__copyright__",
    "__email__",
    "__executable_name__",
    "__license__",
    "__summary__",
    "__title__",
    "__title_clean__",
    "__uri__",
    "__version__",
    "__version_clean__",
    "__version_info__",
]

__author__ = "Julien Moura"
__copyright__ = f"2014 - {date.today().year}, {__author__}"
__email__ = "dev@ingeoveritas.com"
__executable_name__ = "DicoGIS.exe"
__package_name__ = "dicogis"
__icon_path__ = Path("bin/img/DicoGIS_logo_200px.png")
__keywords__ = ["GIS", "metadata", "INSPIRE", "GDAL", "OGR", "data management"]
__license__ = "Apache-2.0"
__notification_sound_path__ = Path("bin/audio/notification_sound_microwave_bell.wav")
__summary__ = (
    "Describe the geospatial datasets of a folder tree or a PostGIS database in an "
    "Excel workbook, JSON or ISO 19139 files, and publish them to a catalog."
)
__title__ = "DicoGIS"
__title_clean__ = "".join(e for e in __title__ if e.isalnum())
__uri_homepage__ = "https://guts.github.io/DicoGIS/"
__uri_repository__ = "https://github.com/Guts/DicoGIS/"
__uri_tracker__ = f"{__uri_repository__}issues/"
__uri__ = __uri_repository__


# version derived from git tags by setuptools-scm, which writes it to _version.py
# at build/install time (see [tool.setuptools_scm] in pyproject.toml)
try:
    from dicogis._version import version as __version__
except ImportError:
    # not built nor installed from a git checkout: installed metadata if any
    try:
        __version__ = metadata.version(__package_name__)
    except metadata.PackageNotFoundError:
        __version__ = "0.0.0.dev0"

# without the development and local parts: 4.1.1.dev3+g23e24de -> 4.1.1
__version_clean__: str = __version__.split(".dev")[0].split("+")[0]
__version_info__ = tuple(
    [
        int(num) if num.isdigit() else num
        for num in __version__.replace("-", ".", 1).split(".")
    ]
)

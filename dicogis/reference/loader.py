#! python3  # noqa: E265

"""Read the reference from a folder, its index file or a URL.

The index (index.json) lists the schema files and the files of dataset models of each
locale, relative to it. A URL is read through dicogis.utils.http, so through the network
of QGIS inside QGIS, and its files are kept in a cache to work offline, like the schemas
the dataset models point to.
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from hashlib import sha256
from os import getenv
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urljoin

# project
from dicogis.reference.catalog import ReferenceAttribute, ReferenceCatalog
from dicogis.reference.errors import ReferenceSourceError, ReferenceVersionError
from dicogis.reference.models import DatasetModel, ModelMatcher
from dicogis.utils.app_dir import get_cache_dir
from dicogis.utils.http import HttpClient, HttpError, get_http_client
from dicogis.utils.str2bool import str2bool
from dicogis.utils.texts import normalize_language_code


if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


__all__ = [
    "ReferenceSettings",
    "ReferenceSourceError",
    "ReferenceVersionError",
    "load_reference",
]


# ##############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

# environment variable giving the reference: a folder or the URL of its index.json
REFERENCE_SOURCE_ENV_VAR = "DICOGIS_REFERENCE_SOURCE"
# environment variable turning the reference off, without unsetting its source
REFERENCE_ENABLED_ENV_VAR = "DICOGIS_REFERENCE_ENABLED"

INDEX_FILENAME = "index.json"
DEFAULT_CACHE_HOURS: float = 24.0
HTTP_TIMEOUT: float = 30.0
# latest version of the reference's format DicoGIS reads (major, minor): a more recent
# one may hold what DicoGIS would misread, such as contexts before 0.2
SUPPORTED_FORMAT: tuple[int, int] = (0, 4)

# language of the inventory (AvailableLocales value) -> its default locales
DEFAULT_LOCALES: dict[str, tuple[str, ...]] = {
    "EN": ("en-GB", "en"),
    "ES": ("es-ES", "es"),
    "FR": ("fr-FR", "fr"),
}


# ##############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class ReferenceSettings:
    """Where and how to read the reference.

    Attributes:
        source: folder holding index.json, path of index.json, or URL of index.json
        locales: locales to read, in the order they're looked up in
        cache_hours: hours before a reference read from a URL is read again
    """

    source: str
    locales: tuple[str, ...]
    cache_hours: float = DEFAULT_CACHE_HOURS

    @classmethod
    def from_environment(
        cls,
        language: str | tuple | None = None,
        source: str | None = None,
        locales: str | Sequence[str] | None = None,
        enabled: bool | None = None,
    ) -> ReferenceSettings | None:
        """Build the settings, from the environment for what isn't given.

        Args:
            language: language of the inventory, giving the default locales
            source: where the reference is. Defaults to the
                DICOGIS_REFERENCE_SOURCE environment variable.
            locales: locales to read, as a list or separated by ";". Defaults to the
                DICOGIS_REFERENCE_LOCALES environment variable, then to the locales
                of the language.
            enabled: use the reference. Defaults to the DICOGIS_REFERENCE_ENABLED
                environment variable, true when unset.

        Returns:
            settings, or None if the reference is disabled or no source is set
        """
        if enabled is None:
            enabled = bool(str2bool(getenv(REFERENCE_ENABLED_ENV_VAR, "true")))
        source = (source or getenv(REFERENCE_SOURCE_ENV_VAR) or "").strip()
        if not enabled or not source:
            return None
        return cls(
            source=source,
            locales=resolve_locales(
                locales or getenv("DICOGIS_REFERENCE_LOCALES"), language
            ),
            cache_hours=_cache_hours(),
        )


class _FileReader:
    """Reads the files of a reference on disk."""

    def __init__(self, source: str) -> None:
        """Locate the folder of the reference.

        Args:
            source: folder holding index.json, or path of index.json
        """
        path = Path(source).expanduser()
        self.root = path if path.is_dir() else path.parent

    def read_json(self, relative_path: str) -> dict:
        """Read a JSON file of the reference.

        Args:
            relative_path: path relative to the index, or absolute

        Raises:
            ReferenceSourceError: if the file can't be read

        Returns:
            its content
        """
        path = self.root / relative_path
        try:
            content = path.read_bytes()
        except OSError as err:
            raise ReferenceSourceError(f"{path}: can't be read. {err}") from err
        return _parse_json(content, str(path))


class _UrlReader:
    """Reads the files of a reference from a URL, through a cache."""

    def __init__(
        self,
        index_url: str,
        http_client: HttpClient | None,
        cache_folder: Path,
        cache_hours: float,
    ) -> None:
        """Prepare the reading.

        Args:
            index_url: URL of index.json, which relative paths are resolved against
            http_client: client reading the URLs, the one of the environment if None
            cache_folder: where the files are kept
            cache_hours: hours a kept file is used without being read again
        """
        self.index_url = index_url
        self.http_client = http_client
        self.cache_folder = cache_folder
        self.cache_hours = cache_hours

    def read_json(self, relative_path: str) -> dict:
        """Read a JSON file of the reference, from the cache while it's recent.

        A file that can't be downloaded is taken from the cache, however old.

        Args:
            relative_path: path relative to the index, or absolute URL

        Raises:
            ReferenceSourceError: if the file can't be downloaded nor found in cache

        Returns:
            its content
        """
        url = urljoin(self.index_url, relative_path)
        cached = self.cache_folder / sha256(url.encode("utf-8")).hexdigest()
        if cached.is_file() and (
            time.time() - cached.stat().st_mtime < self.cache_hours * 3600
        ):
            return _parse_json(cached.read_bytes(), url)

        try:
            if self.http_client is None:
                self.http_client = get_http_client()
            response = self.http_client.request("GET", url, timeout=HTTP_TIMEOUT)
            response.raise_for_status()
            content = response.content
            _parse_json(content, url)
        except (HttpError, ReferenceSourceError) as err:
            if cached.is_file():
                logger.warning(f"{url} can't be read, using its cached copy: {err}")
                return _parse_json(cached.read_bytes(), url)
            raise ReferenceSourceError(f"{url}: can't be read. {err}") from err

        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(content)
        return _parse_json(content, url)


# ##############################################################################
# ########## Functions #############
# ##################################


def resolve_locales(
    locales: str | Sequence[str] | None, language: str | tuple | None = None
) -> tuple[str, ...]:
    """Determine the locales to read.

    Args:
        locales: locales, as a list or separated by ";", e.g. "fr-FR;fr"
        language: language of the inventory, used when no locale is given

    Returns:
        locales, without duplicates, in their order
    """
    if isinstance(locales, str):
        locales = locales.split(";")
    resolved = tuple(
        dict.fromkeys(locale.strip() for locale in locales or () if locale.strip())
    )
    return resolved or DEFAULT_LOCALES[normalize_language_code(language)]


def load_reference(
    settings: ReferenceSettings,
    http_client: HttpClient | None = None,
    cache_folder: Path | None = None,
) -> ReferenceCatalog:
    """Read the reference, for the locales of the settings.

    Args:
        settings: where and how to read the reference
        http_client: client reading a URL. Defaults to the one of the environment.
        cache_folder: where the files read from a URL are kept. Defaults to
            reference/ in the cache folder (get_cache_dir()).

    Raises:
        ReferenceSourceError: if the index or a schema can't be read
        ReferenceVersionError: if the reference is more recent than DicoGIS

    Returns:
        the attributes of the reference
    """
    cache_root = cache_folder or get_cache_dir() / "reference"
    # schemas the dataset models point to, from any site
    schemas_reader = _UrlReader(
        index_url="",
        http_client=http_client,
        cache_folder=cache_root / "schemas",
        cache_hours=settings.cache_hours,
    )
    reader: _FileReader | _UrlReader
    if settings.source.startswith(("http://", "https://")):
        reader = _UrlReader(
            index_url=settings.source,
            http_client=http_client,
            cache_folder=cache_root
            / sha256(settings.source.encode("utf-8")).hexdigest()[:16],
            cache_hours=settings.cache_hours,
        )
    else:
        reader = _FileReader(settings.source)

    index = reader.read_json(INDEX_FILENAME)
    locales_files = index.get("locales")
    if not isinstance(locales_files, dict):
        raise ReferenceSourceError(
            f"{settings.source}: the index lists no locale ('locales')."
        )
    models_files = index.get("models")
    if not isinstance(models_files, dict):
        models_files = {}
    # up to 0.2.0, a single version stood for the format and the data
    format_version = str(index.get("format_version") or index.get("version") or "")
    check_version(format_version, settings.source)

    catalog = ReferenceCatalog(
        name=str(index.get("name", "")),
        version=str(index.get("version", "")),
        format_version=format_version,
        source=settings.source,
        locales=tuple(
            locale
            for locale in settings.locales
            if locale in locales_files or locale in models_files
        ),
    )
    models: dict[str, list[DatasetModel]] = {}
    for locale in catalog.locales:
        for models_path in models_files.get(locale, []):
            models.setdefault(locale, []).extend(
                model
                for descriptor in reader.read_json(models_path).get("models", [])
                if isinstance(descriptor, dict)
                and (model := DatasetModel.from_descriptor(descriptor, locale))
            )
    catalog.model_matcher = ModelMatcher(
        models, catalog.locales, _schema_reader(reader, schemas_reader)
    )
    for locale in catalog.locales:
        for schema_path in locales_files.get(locale, []):
            schema = reader.read_json(schema_path)
            schema_name = str(schema.get("name") or Path(schema_path).stem)
            catalog.add(
                attribute
                for descriptor in schema.get("fields", [])
                if isinstance(descriptor, dict)
                and (
                    attribute := ReferenceAttribute.from_descriptor(
                        descriptor, locale=locale, schema=schema_name
                    )
                )
            )

    missing = set(settings.locales) - set(catalog.locales)
    if missing:
        logger.info(
            f"Reference {settings.source}: no schema for the locales "
            f"{', '.join(sorted(missing))}."
        )
    logger.info(
        f"Reference {catalog.name} {catalog.version} read from {settings.source}: "
        f"{len(catalog.attributes)} attributes and {len(catalog.models)} dataset "
        f"models for {', '.join(catalog.locales)}."
    )
    return catalog


def _schema_reader(
    reader: _FileReader | _UrlReader, schemas_reader: _UrlReader
) -> Callable[[str], dict]:
    """Build the reading of the schemas the dataset models point to.

    Args:
        reader: reader of the reference, for a path relative to its index
        schemas_reader: reader of a URL

    Returns:
        function reading a schema from its URL, or its path relative to the index
    """

    def read_schema(location: str) -> dict:
        if location.startswith(("http://", "https://")):
            return schemas_reader.read_json(location)
        return reader.read_json(location)

    return read_schema


def check_version(version: str, source: str) -> None:
    """Refuse a reference more recent than what DicoGIS knows how to read.

    Only the major and minor numbers count: a patch of the format changes its
    documentation only.

    Args:
        version: version of the format of the reference, from its index: its
            format_version, e.g. 0.3.0, or its version up to 0.2.0
        source: where the reference is read from, for the messages

    Raises:
        ReferenceVersionError: if its major or minor number is more recent
    """
    found = re.match(r"^\s*v?(\d+)\.(\d+)", version)
    if not found:
        logger.warning(
            f"Reference {source}: format version '{version}' unknown, read as "
            f"{'.'.join(map(str, SUPPORTED_FORMAT))}."
        )
        return
    if (int(found[1]), int(found[2])) > SUPPORTED_FORMAT:
        message = (
            f"Reference {source}: format {version} is more recent than the ones "
            f"this DicoGIS reads (up to {'.'.join(map(str, SUPPORTED_FORMAT))}.x), "
            "it's ignored. Update DicoGIS to use it."
        )
        logger.warning(message)
        raise ReferenceVersionError(message)


def _cache_hours() -> float:
    """Read how long a reference read from a URL is kept.

    Returns:
        value of the DICOGIS_REFERENCE_CACHE_HOURS environment variable, or the
        default one if it's unset or isn't a number of hours, 0 or more
    """
    value = getenv("DICOGIS_REFERENCE_CACHE_HOURS")
    if not value:
        return DEFAULT_CACHE_HOURS
    try:
        hours = float(value)
    except ValueError:
        hours = -1.0
    if hours < 0:
        logger.warning(
            f"Invalid DICOGIS_REFERENCE_CACHE_HOURS value: '{value}'. "
            f"Using the default one: {DEFAULT_CACHE_HOURS}."
        )
        return DEFAULT_CACHE_HOURS
    return hours


def _parse_json(content: bytes, location: str) -> dict:
    """Decode a JSON object.

    Args:
        content: bytes to decode
        location: where they come from, for the error

    Raises:
        ReferenceSourceError: if it isn't a JSON object

    Returns:
        the object
    """
    try:
        decoded = json.loads(content)
    except ValueError as err:
        raise ReferenceSourceError(f"{location}: invalid JSON. {err}") from err
    if not isinstance(decoded, dict):
        raise ReferenceSourceError(f"{location}: a JSON object was expected.")
    return decoded

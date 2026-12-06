#! python3  # noqa: E265

"""Sample datasets and what DicoGIS makes of them, generated when the documentation
is built: the examples of the metadata read (usage/metadata.md) and the files to
download, made by the documented version of DicoGIS.

The datasets are small and made up, written with GDAL: nothing to download, no
license. Their PostGIS tables are written in the database of the service named by
the DICOGIS_DOCS_PG_SERVICE environment variable, in their own schema, dropped and
created again: without it, the PostGIS examples are left out.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# standard
import json
import re
import subprocess
import sys
from array import array
from dataclasses import dataclass, field
from datetime import date, datetime
from os import environ
from pathlib import Path
from shutil import copyfile, make_archive, rmtree
from tempfile import TemporaryDirectory

# 3rd party
from openpyxl import load_workbook
from osgeo import gdal, ogr, osr
from sphinx.util import logging

# project
from dicogis.export.to_xlsx import SHEETS
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

DOCS_DIR = Path(__file__).parent
REPO_DIR = DOCS_DIR.parent
# generated files, not versioned
SAMPLES_DIR = DOCS_DIR / "_samples"
# examples read from the workbook, and how it was made
EXAMPLES_FILE = SAMPLES_DIR / "examples.json"

# name of the folder of the datasets, so of the outputs too
DATASETS_NAME = "dicogis_samples"
PG_SERVICE_ENV_VAR = "DICOGIS_DOCS_PG_SERVICE"
PG_SCHEMA = "dicogis_samples"

# examples shown in the pages, by sheet: the others are in the workbook only
MAX_EXAMPLES = 2
# characters of a value shown in a table of the pages
MAX_EXAMPLE_LENGTH = 100

# a made up town, in RGF93 / Lambert-93 around (842000, 6519000), in WGS 84 for the
# GeoJSON file
LAMBERT_93 = 2154
WGS_84 = 4326


@dataclass
class SampleLayer:
    """A layer of a sample dataset.

    Attributes:
        name: layer name
        geometry_type: OGR geometry type
        epsg: EPSG code of the CRS, None for a dataset without CRS (DXF)
        fields: name, OGR type and width of the fields
        features: values of the fields then WKT geometry, of each feature
        options: layer creation options
    """

    name: str
    geometry_type: int
    epsg: int | None
    fields: list[tuple[str, int, int]] = field(default_factory=list)
    features: list[tuple] = field(default_factory=list)
    options: list[str] = field(default_factory=list)


def _box(x: float, y: float, width: float, height: float) -> str:
    """WKT of a rectangle.

    Args:
        x: west
        y: south
        width: width
        height: height

    Returns:
        WKT polygon
    """
    return (
        f"POLYGON (({x} {y}, {x + width} {y}, {x + width} {y + height}, "
        f"{x} {y + height}, {x} {y}))"
    )


STATIONS = SampleLayer(
    name="bike_stations",
    geometry_type=ogr.wkbPoint,
    epsg=LAMBERT_93,
    fields=[
        ("id", ogr.OFTInteger, 0),
        ("name", ogr.OFTString, 50),
        ("opened", ogr.OFTDate, 0),
        ("capacity", ogr.OFTInteger, 0),
    ],
    features=[
        (1, "Town hall", "2019-04-01", 24, "POINT (842150 6519210)"),
        (2, "Railway station", "2019-04-01", 40, "POINT (843020 6518640)"),
        (3, "Riverside", "2021-06-15", 16, "POINT (841480 6519870)"),
        (4, "University", "2023-09-04", 32, "POINT (843760 6520330)"),
    ],
)

DISTRICTS = SampleLayer(
    name="districts",
    geometry_type=ogr.wkbPolygon,
    epsg=WGS_84,
    fields=[
        ("code", ogr.OFTString, 5),
        ("name", ogr.OFTString, 50),
        ("population", ogr.OFTInteger, 0),
    ],
    features=[
        ("D01", "Old town", 12480, _box(4.83, 45.75, 0.02, 0.015)),
        ("D02", "Riverside", 8315, _box(4.85, 45.75, 0.025, 0.015)),
        ("D03", "Campus", 5902, _box(4.83, 45.765, 0.045, 0.012)),
    ],
)

SCHOOLS = SampleLayer(
    name="schools",
    geometry_type=ogr.wkbPoint,
    epsg=LAMBERT_93,
    fields=[("name", ogr.OFTString, 80), ("pupils", ogr.OFTInteger, 0)],
    features=[
        ("Jean Moulin primary school", 212, "POINT (842410 6519380)"),
        ("Lumière secondary school", 540, "POINT (843180 6520010)"),
        ("Saint-Exupéry primary school", 168, "POINT (841720 6518920)"),
    ],
)

# empty: DicoGIS warns about it
PROJECTS = SampleLayer(
    name="building_projects",
    geometry_type=ogr.wkbPolygon,
    epsg=LAMBERT_93,
    fields=[("label", ogr.OFTString, 80), ("start", ogr.OFTDate, 0)],
)

SITE_PLAN = SampleLayer(
    name="entities",
    geometry_type=ogr.wkbLineString,
    epsg=None,
    features=[
        ("LINESTRING (0 0, 40 0, 40 25, 0 25, 0 0)",),
        ("LINESTRING (12 0, 12 25)",),
        ("LINESTRING (28 0, 28 25)",),
    ],
)

ROADS = SampleLayer(
    name="roads",
    geometry_type=ogr.wkbLineString,
    epsg=LAMBERT_93,
    fields=[("name", ogr.OFTString, 80), ("lanes", ogr.OFTInteger, 0)],
    features=[
        ("Avenue de la République", 4, "LINESTRING (841200 6519000, 843900 6519400)"),
        ("Rue des Écoles", 2, "LINESTRING (842400 6518600, 842500 6520200)"),
        ("Chemin du Moulin", 1, "LINESTRING (841500 6519800, 842100 6520500)"),
    ],
    options=[
        f"SCHEMA={PG_SCHEMA}",
        "GEOMETRY_NAME=geom",
        "DESCRIPTION=Roads of the town, with their number of lanes",
    ],
)


# ############################################################################
# ########## Functions #############
# ##################################


def _srs(epsg: int) -> osr.SpatialReference:
    """CRS from its EPSG code, in the order longitude/latitude.

    Args:
        epsg: EPSG code

    Returns:
        spatial reference
    """
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def _write_layer(dataset: gdal.Dataset, sample: SampleLayer) -> None:
    """Write a sample layer into an open vector dataset.

    Args:
        dataset: dataset open for writing
        sample: layer to write
    """
    layer = dataset.CreateLayer(
        sample.name,
        srs=_srs(sample.epsg) if sample.epsg else None,
        geom_type=sample.geometry_type,
        options=sample.options,
    )
    for name, field_type, width in sample.fields:
        field_definition = ogr.FieldDefn(name, field_type)
        field_definition.SetWidth(width)
        layer.CreateField(field_definition)

    for *values, wkt in sample.features:
        feature = ogr.Feature(layer.GetLayerDefn())
        for index, value in enumerate(values):
            feature.SetField(index, value)
        feature.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
        layer.CreateFeature(feature)


def _write_vector(path: Path, driver: str, *samples: SampleLayer) -> None:
    """Write a vector dataset, with its layers.

    Args:
        path: dataset path
        driver: GDAL driver name
        samples: layers
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    dataset = gdal.GetDriverByName(driver).Create(str(path), 0, 0, 0, gdal.GDT_Unknown)
    for sample in samples:
        _write_layer(dataset, sample)
    dataset.Close()


def _write_rasters(folder: Path) -> None:
    """Write the sample rasters: an elevation model (GeoTIFF, one band) and an aerial
    photograph (JPEG, three bands, georeferenced by a world file).

    Args:
        folder: output folder
    """
    folder.mkdir(parents=True, exist_ok=True)
    lambert_93 = _srs(LAMBERT_93).ExportToWkt()

    # elevation: a slope from 180 to 240 m, 25 m pixels
    columns, rows = 120, 80
    elevation = gdal.GetDriverByName("GTiff").Create(
        str(folder / "elevation.tif"),
        columns,
        rows,
        1,
        gdal.GDT_Float32,
        options=["COMPRESS=DEFLATE", "TILED=YES"],
    )
    elevation.SetGeoTransform((841000, 25, 0, 6521000, 0, -25))
    elevation.SetProjection(lambert_93)
    band = elevation.GetRasterBand(1)
    band.SetNoDataValue(-9999)
    for row in range(rows):
        level = 240 - 60 * row / rows
        band.WriteRaster(0, row, columns, 1, array("f", [level] * columns).tobytes())
    elevation.Close()

    # aerial photograph: color bands, 50 cm pixels
    columns, rows = 400, 300
    photo = gdal.GetDriverByName("MEM").Create("", columns, rows, 3, gdal.GDT_Byte)
    photo.SetGeoTransform((842000, 0.5, 0, 6519300, 0, -0.5))
    photo.SetProjection(lambert_93)
    for index, level in enumerate((96, 128, 72), start=1):
        photo.GetRasterBand(index).Fill(level)
    gdal.GetDriverByName("JPEG").CreateCopy(
        str(folder / "aerial_photo.jpg"), photo, options=["WORLDFILE=YES"]
    ).Close()


def _write_datasets(root: Path) -> None:
    """Write the sample datasets, one folder per kind.

    Args:
        root: folder of the datasets
    """
    _write_vector(root / "vectors/bike_stations.shp", "ESRI Shapefile", STATIONS)
    _write_vector(root / "vectors/districts.geojson", "GeoJSON", DISTRICTS)
    _write_rasters(root / "rasters")
    _write_vector(root / "databases/town_equipment.gpkg", "GPKG", SCHOOLS, PROJECTS)
    _write_vector(root / "cad/site_plan.dxf", "DXF", SITE_PLAN)


def _write_postgis(pg_service: str) -> list[str]:
    """Write the sample tables in their own schema, created again.

    Args:
        pg_service: name of the PostgreSQL connection service

    Returns:
        the other schemas of the database, to leave out of the inventory
    """
    database = gdal.OpenEx(f"PG:service={pg_service}", gdal.OF_VECTOR | gdal.OF_UPDATE)
    try:
        database.ExecuteSQL(
            f"DROP SCHEMA IF EXISTS {PG_SCHEMA} CASCADE; CREATE SCHEMA {PG_SCHEMA}"
        )
        _write_layer(database, ROADS)
        database.ExecuteSQL(
            # S608: the schema is a constant of this module
            f"CREATE VIEW {PG_SCHEMA}.main_roads AS "  # noqa: S608
            f"SELECT * FROM {PG_SCHEMA}.roads WHERE lanes > 1; "
            f"COMMENT ON VIEW {PG_SCHEMA}.main_roads IS 'Roads with several lanes'"
        )
        schemas = database.ExecuteSQL(
            "SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg\\_%' "  # noqa: S608
            f"AND nspname NOT IN ('information_schema', '{PG_SCHEMA}')"
        )
        other_schemas = sorted(feature.GetField(0) for feature in schemas)
        database.ReleaseResultSet(schemas)
    finally:
        # GDAL holds a transaction, and its locks, until the dataset is closed
        database.Close()
    return other_schemas


def _inventory(arguments: list[str]) -> None:
    """Run the inventory command of the documented DicoGIS.

    Args:
        arguments: arguments of the command

    Raises:
        RuntimeError: when the command fails
    """
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "dicogis.cli.main", "inventory", *arguments],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"dicogis-cli inventory {' '.join(arguments)} failed:\n{result.stderr}"
        )


def _sources_mtime() -> float:
    """Last change of what the samples are made from: this module and DicoGIS.

    Returns:
        modification time of the latest changed file
    """
    sources = [
        Path(__file__),
        *REPO_DIR.glob("dicogis/**/*.py"),
        *REPO_DIR.glob("dicogis/locale/*.xml"),
    ]
    return max(source.stat().st_mtime for source in sources)


def _example_value(value: object, kind: str, root: Path) -> str:
    """Format a value of the workbook for a table of the pages: as Excel shows it,
    paths relative to the folder of the datasets, cut when too long.

    Args:
        value: value of the cell
        kind: kind of the column (XlsxColumn.kind)
        root: folder of the datasets, as written in the workbook

    Returns:
        Markdown text
    """
    if value is None or value == "":
        return ""
    if kind == "link":
        # =HYPERLINK("target", "label")
        value = re.match(r'=HYPERLINK\("([^"]*)"', str(value)).group(1)
    if isinstance(value, (datetime, date)):
        return f"{value:%Y-%m-%d}"
    if kind == "coord":
        return f"{value:.4f}"
    if kind == "size":
        for unit, factor in (("KB", 1e3), ("MB", 1e6), ("GB", 1e9)):
            if value < factor * 1000 or unit == "GB":
                return f"{value / factor:.1f} {unit}"
    if kind == "int":
        return f"{value:,}"
    if kind == "float":
        return f"{value:g}"

    text = " ".join(str(value).replace(str(root), DATASETS_NAME).split())
    if len(text) > MAX_EXAMPLE_LENGTH:
        text = f"{text[:MAX_EXAMPLE_LENGTH].rstrip()}…"
    text = re.sub(r"([\\`*_|<>\[\]])", r"\\\1", text)
    # paths may break after their separators, rather than anywhere
    return text.replace("/", "/\u200b")


def _read_examples(workbook_path: Path, root: Path) -> dict[str, list[dict[str, str]]]:
    """Read the first rows of each sheet of the workbook.

    Args:
        workbook_path: workbook made by DicoGIS, in English
        root: folder of the datasets, as written in the workbook

    Returns:
        by sheet id (dicogis.export.to_xlsx.SHEETS), the rows: value by column key
    """
    labels = TextsManager().load_texts(language_code="EN")
    workbook = load_workbook(workbook_path)
    examples = {}
    for sheet_id, (title_key, columns) in SHEETS.items():
        title = labels.get(title_key, title_key)
        if title not in workbook.sheetnames:
            continue
        columns_by_header = {
            labels.get(column.key, column.key): column for column in columns
        }
        rows = workbook[title].iter_rows(values_only=True)
        headers = next(rows)
        examples[sheet_id] = [
            {
                columns_by_header[header].key: _example_value(
                    value, columns_by_header[header].kind, root
                )
                for header, value in zip(headers, row, strict=True)
                if header in columns_by_header
            }
            for row, _ in zip(rows, range(MAX_EXAMPLES), strict=False)
        ]
    return examples


def generate_samples() -> dict:
    """Make the sample datasets, run DicoGIS on them in each output format and read
    examples from the workbook. Kept as long as neither this module nor DicoGIS
    change, and the PostGIS service stays the same.

    Returns:
        the PostGIS service used (None without), the command run, the examples by
        sheet id
    """
    pg_service = environ.get(PG_SERVICE_ENV_VAR) or None
    if EXAMPLES_FILE.is_file() and EXAMPLES_FILE.stat().st_mtime > _sources_mtime():
        samples = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))
        if samples["pg_service"] == pg_service:
            return samples

    gdal.UseExceptions()
    rmtree(SAMPLES_DIR, ignore_errors=True)
    SAMPLES_DIR.mkdir(parents=True)

    with TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir) / DATASETS_NAME
        _write_datasets(root)
        make_archive(
            str(SAMPLES_DIR / DATASETS_NAME),
            "zip",
            root_dir=tmp_dir,
            base_dir=root.name,
        )

        sources = ["--input-folder", root.name]
        if pg_service:
            sources += [
                "--pg-services",
                pg_service,
                "--pg-excluded-schemas",
                ",".join(_write_postgis(pg_service)),
            ]
        else:
            logger.info(
                f"{PG_SERVICE_ENV_VAR} is not set: no PostGIS table in the samples."
            )
        options = ["--language", "EN", "--no-opt-open-output", "--no-opt-notify-sound"]
        # the command, as shown in the pages: run from the parent folder of the
        # datasets
        command = ["dicogis-cli", "inventory", *sources, "--language", "EN"]
        sources[1] = str(root)

        workbook = SAMPLES_DIR / f"{DATASETS_NAME}.xlsx"
        _inventory(
            [*sources, *options, "--opt-prettify-size", "--output-path", str(workbook)]
        )
        for output_format in ("json", "udata", "iso19139"):
            output = Path(tmp_dir) / output_format
            _inventory(
                [
                    *sources,
                    *options,
                    "--output-format",
                    output_format,
                    "--output-path",
                    str(output),
                ]
            )
            make_archive(
                str(SAMPLES_DIR / f"{DATASETS_NAME}_{output_format}"), "zip", output
            )
            # one file of each, shown in the pages
            for example in output.glob(f"*{STATIONS.name}*"):
                copyfile(example, SAMPLES_DIR / f"{output_format}_{example.name}")

        samples = {
            "pg_service": pg_service,
            "command": command,
            "examples": _read_examples(workbook, root),
        }

    EXAMPLES_FILE.write_text(json.dumps(samples, indent=2), encoding="utf-8")
    return samples

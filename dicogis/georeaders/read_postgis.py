#! python3  # noqa: E265


# ############################################################################
# ######### Libraries #############
# #################################


# Standard library
import logging
from collections.abc import Iterable

# 3rd party libraries
from osgeo import gdal, ogr

# package
from dicogis.constants import GDAL_POSTGIS_OPEN_OPTIONS
from dicogis.georeaders.base_georeader import GeoReaderBase
from dicogis.models.database_connection import DatabaseConnection
from dicogis.models.metadataset import MetaDatabaseTable


# ############################################################################
# ######### Globals ############
# ##############################

# handling GDAL/OGR specific exceptions

logger = logging.getLogger(__name__)

# ############################################################################
# ######### Functions #############
# #################################


def parse_schemas(values: Iterable[str] | str | None) -> tuple[str, ...]:
    """Read a list of schemas names, as typed: separated by commas, by spaces (an
    environment variable split by the CLI), or both.

    Args:
        values: schemas names, or strings holding several of them

    Returns:
        schemas names, without blanks nor duplicates, in their order
    """
    if values is None:
        return ()
    if isinstance(values, str):
        values = [values]
    names = [
        name.strip()
        for value in values
        for name in value.replace(",", " ").split()
        if name.strip()
    ]
    return tuple(dict.fromkeys(names))


def schema_of(layer_name: str) -> str:
    """Schema of a PostGIS layer from its name.

    Args:
        layer_name: name of the layer, schema.table; GDAL names the tables of the
            public schema without it

    Returns:
        name of the schema
    """
    schema, separator, _ = layer_name.partition(".")
    return schema if separator else "public"


# ############################################################################
# ######### Classes #############
# #################################


class ReadPostGIS(GeoReaderBase):
    """Read PostGIS database."""

    def __init__(
        self,
        # connection parameters
        host: str | None = None,
        port: int | None = None,
        db_name: str | None = None,
        user: str | None = None,
        password: str | None = None,
        service: str | None = None,
        views_included: bool = True,
        excluded_schemas: Iterable[str] | str | None = None,
        localized_strings: dict | None = None,
    ) -> None:
        """Uses OGR to extract basic informations about geodata stored into a PostGIS
            database.

        Args:
            txt (dict): dictionary of translated texts
            host (str, optional): postgres connection host. Defaults to "localhost".
            port (int, optional): postgres connection port. Defaults to 5432.
            db_name (str, optional): postgres database name. Defaults to "postgis".
            user (str, optional): postgres connection user name. Defaults to "postgres".
            password (str, optional): postgres connection user password. Defaults to \
                "postgres".
            service (Optional[str], optional): name of pg_service to use to connect to \
                the database. If defined, other connection parameters are ignored. \
                Defaults to None.
            views_included (bool, optional): option to include views. Defaults to True.
            excluded_schemas: schemas whose tables are ignored (extensions like tiger
                or topology...), separated by commas or spaces. Defaults to None.
            localized_strings: translated strings. Defaults to the system locale's.
        """

        # Creating variables
        self.conn: ogr.DataSource | None = None
        self.counter_alerts = 0
        # filled on first use by get_relations_comments(), queried once per reader
        self._relations_comments: dict[str, str] | None = None
        self.views_included = views_included
        self.excluded_schemas = parse_schemas(excluded_schemas)

        # connection infos as attributes
        self.db_connection = DatabaseConnection(
            database_name=db_name,
            host=host,
            port=port,
            user_name=user,
            user_password=password,
            service_name=service,
            is_esri_sde=False,
            is_postgis=True,
        )

        super().__init__(
            dataset_type="sgbd_postgis", localized_strings=localized_strings
        )

    def get_connection(self) -> ogr.DataSource | None:
        """Open a connection to the PostgreSQL database using GDAL.

        Returns:
            Optional[ogr.DataSource]: OGR connection
        """
        # a copy: the options of a connection must not leak into the next ones
        gdal_open_options = list(GDAL_POSTGIS_OPEN_OPTIONS)
        # GDAL >= 3.7, 4.0 included
        if int(gdal.VersionInfo("VERSION_NUM")) >= 3070000:
            if self.views_included:
                gdal_open_options.append("SKIP_VIEWS=NO")
                logger.info("PostgreSQL views enabled.")
            else:
                gdal_open_options.append("SKIP_VIEWS=YES")
                logger.info("PostgreSQL views disabled.")
        else:
            logger.info(
                "Your GDAL version is too old (< 3.7) to handle SKIP_VIEWS option."
            )

        try:
            conn: gdal.Dataset = gdal.OpenEx(
                self.db_connection.pg_connection_uri,
                gdal.OF_READONLY | gdal.OF_VECTOR | gdal.OF_VERBOSE_ERROR,
                open_options=gdal_open_options,
            )
            logger.info(
                f"Access granted: connecting people to {conn.GetLayerCount()} tables!"
            )
            self.db_connection.state_msg = "OK"
            self.conn = conn
            return conn
        except Exception as err:
            self.db_connection.state_msg = f"KO: {err}"
            logger.error(f"Connection failed. Check settings. Trace: {err}")
            return None

    def close(self) -> None:
        """Close the connection: GDAL reads within a transaction, whose locks would
        otherwise hold the tables read (ALTER, DROP...) as long as the reader lives,
        the GUI staying open."""
        self.conn = None

    def layers(self) -> list[ogr.Layer]:
        """Tables and views to read: the ones of the connection, but the ones of the
        excluded schemas.

        Returns:
            layers to read
        """
        layers = [
            self.conn.GetLayerByIndex(index)
            for index in range(self.conn.GetLayerCount())
        ]
        if not self.excluded_schemas:
            return layers
        kept = [
            layer
            for layer in layers
            if schema_of(layer.GetName()) not in self.excluded_schemas
        ]
        logger.info(
            f"{len(layers) - len(kept)} tables of the ignored schemas "
            f"({', '.join(self.excluded_schemas)}) left out, {len(kept)} to read."
        )
        return kept

    def get_postgis_version(self) -> str | None:
        """Returns the version of PostGIS extension.

        Returns:
            Optional[str]: PostGIS version
        """
        try:
            sql: ogr.Layer = self.conn.ExecuteSQL("SELECT PostGIS_full_version();")
            pgis_version: ogr.Feature = sql.GetNextFeature()
            pgis_version = pgis_version.GetFieldAsString(0)
            logger.debug(f"PostGIS full version: {pgis_version}")
            self.db_connection.state_msg = "OK"
            return pgis_version
        except Exception as err:
            self.db_connection.state_msg = f"KO: {err}"
            logger.error(f"Trying to retrieve PostGIS versions failed. Trace: {err}")
            return None

    def get_schemas(self) -> set[str]:
        """Return unique set of schemas names accessible by the logged user.

        Returns:
            set[str]: set of schemas names
        """
        sql_schemas = "select nspname from pg_catalog.pg_namespace;"
        pg_schemas: ogr.Layer = self.conn.ExecuteSQL(sql_schemas)
        return {feature["nspname"] for feature in pg_schemas}

    def get_relations_comments(self) -> dict[str, str]:
        """Return comments (COMMENT ON TABLE/VIEW) set on tables and views, keyed by
        their schema-qualified name.

        Returns:
            dict[str, str]: mapping of "schema.relation_name" to its comment, \
                excluding relations without any comment
        """
        sql_comments = (
            "SELECT n.nspname AS schema_name, c.relname AS relation_name, "
            "d.description AS relation_comment "
            "FROM pg_catalog.pg_class AS c "
            "JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace "
            "LEFT JOIN pg_catalog.pg_description AS d "
            "ON d.objoid = c.oid AND d.objsubid = 0 "
            "WHERE c.relkind IN ('r', 'v', 'm', 'p', 'f');"
        )
        if self._relations_comments is not None:
            return self._relations_comments

        try:
            pg_relations: ogr.Layer = self.conn.ExecuteSQL(sql_comments)
            self._relations_comments = {
                f"{feature['schema_name']}.{feature['relation_name']}": feature[
                    "relation_comment"
                ]
                for feature in pg_relations
                if feature["relation_comment"]
            }
        except Exception as err:
            logger.error(f"Unable to retrieve PostgreSQL relations comments: {err}")
            self._relations_comments = {}
        return self._relations_comments

    def _flag_failure(
        self, metadataset: MetaDatabaseTable, err_type: str, err_msg: str
    ) -> None:
        """Flag the table as not processed, or processed with a warning.

        Args:
            metadataset: metadataset of the table
            err_type: type of the error, a key of the translated strings when there
                is one (err_nobjet...)
            err_msg: message of the error
        """
        self.counter_alerts += 1
        metadataset.processing_succeeded = False
        metadataset.processing_error_type = err_type
        metadataset.processing_error_msg = err_msg

    def infos_dataset(
        self,
        layer: ogr.Layer,
        metadataset: MetaDatabaseTable | None = None,
    ) -> MetaDatabaseTable | None:
        """Extract metadata from a PostGIS table or view.

        Each table is judged on its own: a reader goes through every table of a
        database, the alerts and the GDAL messages of a table mustn't be blamed on the
        next ones. An empty table keeps its structure (fields, geometry type, SRS),
        with a warning.

        Args:
            layer: input PostGIS layer
            metadataset: metadataset to fill. Defaults to a new one.

        Returns:
            metadataset of the table
        """
        if metadataset is None:
            metadataset = MetaDatabaseTable(
                format_gdal_long_name=self.conn.GetDriver().LongName,
                format_gdal_short_name=self.conn.GetDriver().ShortName,
                database_connection=self.db_connection,
                dataset_type="sgbd_postgis",
            )
        self.gdal_err.reset()

        # check layer type
        if not isinstance(layer, ogr.Layer):
            metadataset.name = str(layer)
            self._flag_failure(
                metadataset,
                err_type="err_postgis_layer",
                err_msg="Not a OGR layer (no PostGIS table/view)",
            )
            logger.error(
                f"OGR: {layer} is not a valid OGR layer (no PostGIS table/view)."
            )
            return metadataset

        # sgbd info
        if not self.db_connection.sgbd_schemas:
            self.db_connection.sgbd_schemas = self.get_schemas()
        if not self.db_connection.sgbd_version:
            self.db_connection.sgbd_version = self.get_postgis_version()

        # layer name: schema.table, but for the tables of the public schema
        metadataset.name = layer.GetName()
        logger.info(f"Analyzing layer: {metadataset.name}")
        metadataset.schema_name, _, relation = metadataset.name.rpartition(".")
        if not metadataset.schema_name:
            metadataset.schema_name = "public"

        # raising forbidden access
        try:
            metadataset.features_objects_count = layer.GetFeatureCount()
        except Exception as err:
            mess = str(err).split("\n")[0]
            self._flag_failure(
                metadataset, err_type=str(self.gdal_err.err_type), err_msg=mess
            )
            logger.error(f"Unable to count objects for {layer.GetName()}. Trace: {err}")
            return metadataset

        # relation comment (COMMENT ON TABLE/VIEW), if any
        metadataset.description = self.get_relations_comments().get(
            f"{metadataset.schema_name}.{relation}"
        )

        # structure: known even for an empty table
        metadataset.feature_attributes = self.get_fields_details(
            ogr_layer_definition=layer.GetLayerDefn()
        )
        metadataset.geometry_type = self.get_geometry_type(layer)
        (
            metadataset.crs_name,
            metadataset.crs_registry,
            metadataset.crs_registry_code,
            metadataset.crs_type,
        ) = self.get_srs_details(dataset_or_layer=layer)

        if metadataset.features_objects_count == 0:
            # no extent to compute: GDAL gives (0, 0, 0, 0)
            self._flag_failure(
                metadataset,
                err_type="err_nobjet",
                err_msg=self.localized_strings.get("err_nobjet", "No object.").strip(),
            )
            return metadataset

        # spatial extent
        metadataset.bbox = self.get_extent_as_tuple(dataset_or_layer=layer)
        metadataset.bbox_wgs84 = self.get_extent_wgs84(dataset_or_layer=layer)

        if metadataset.geometry_type is None:
            self._flag_failure(
                metadataset,
                err_type=str(self.gdal_err.err_type),
                err_msg=self.gdal_err.err_msg or "Unknown geometry type.",
            )
        elif self.gdal_err.err_level >= gdal.CE_Failure:
            # an error GDAL raised while reading this table, not a previous one
            self._flag_failure(
                metadataset,
                err_type=str(self.gdal_err.err_type),
                err_msg=self.gdal_err.err_msg,
            )
        else:
            metadataset.processing_succeeded = True

        return metadataset

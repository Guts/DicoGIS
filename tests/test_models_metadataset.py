#! python3  # noqa E265

"""
Usage from the repo root folder:

.. code-block:: bash
    # for whole tests
    python -m unittest tests.test_models_metadataset
    # for specific test
    python -m unittest tests.test_models_metadataset.TestPathAsStr.test_path_instance
"""

# standard library
import unittest
from pathlib import Path
from unittest.mock import patch

# project
from dicogis.models.database_connection import DatabaseConnection
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaDataset,
    MetaRasterDataset,
    MetaVectorDataset,
)


# ############################################################################
# ########## Classes #############
# ################################


class TestUuid(unittest.TestCase):
    """Test MetaDataset.uuid."""

    def _table(self, name: str, **connection_overrides) -> MetaDatabaseTable:
        connection = dict(
            database_name="db",
            host="h",
            port=5432,
            user_name="alice",
            service_name=None,
        )
        connection.update(connection_overrides)
        return MetaDatabaseTable(
            name=name, database_connection=DatabaseConnection(**connection)
        )

    def test_same_dataset_keeps_its_uuid_when_its_content_changes(self):
        before = MetaVectorDataset(
            path=Path("data/parcels.shp"), features_objects_count=1, bbox=(0, 0, 1, 1)
        )
        after = MetaVectorDataset(
            path=Path("data/parcels.shp"), features_objects_count=2, bbox=(0, 0, 2, 2)
        )

        self.assertEqual(before.uuid, after.uuid)
        self.assertNotEqual(before.signature(), after.signature())

    def test_homonyms_in_different_folders_differ(self):
        self.assertNotEqual(
            MetaDataset(path=Path("a/parcels.shp")).uuid,
            MetaDataset(path=Path("b/parcels.shp")).uuid,
        )

    def test_value_is_frozen(self):
        """Changing it would duplicate every record already published."""
        table = self._table("public.roads")

        self.assertEqual(table.uuid, "6a4e5ba7-e7dd-533a-a57c-42632717ecfe")

    def test_tables_of_a_database_differ(self):
        self.assertNotEqual(
            self._table("public.roads").uuid, self._table("public.rivers").uuid
        )

    def test_same_table_name_in_two_schemas_differs(self):
        self.assertNotEqual(self._table("a.roads").uuid, self._table("b.roads").uuid)

    def test_unqualified_table_name_uses_the_schema(self):
        self.assertEqual(self._table("roads").uuid, self._table("public.roads").uuid)

    def test_table_uuid_does_not_depend_on_the_user(self):
        self.assertEqual(
            self._table("public.roads", user_name="alice").uuid,
            self._table("public.roads", user_name="bob").uuid,
        )

    def test_table_through_a_service(self):
        self.assertNotEqual(
            self._table("public.roads", service_name="a").uuid,
            self._table("public.roads", service_name="b").uuid,
        )

    def test_no_location_means_no_uuid(self):
        self.assertIsNone(MetaVectorDataset(name="layer_of_a_gpkg").uuid)
        self.assertIsNone(MetaDatabaseTable(name="public.roads").uuid)


class TestPathAsStr(unittest.TestCase):
    """Test MetaDataset.path_as_str."""

    def test_path_instance_is_resolved(self):
        metadataset = MetaDataset(path=Path("data/parcels.shp"))

        self.assertEqual(
            metadataset.path_as_str, str(Path("data/parcels.shp").resolve())
        )

    def test_no_path_and_not_a_database_table_returns_none(self):
        metadataset = MetaDataset(path=None)

        self.assertIsNone(metadataset.path_as_str)

    @patch("dicogis.models.database_connection.pgserviceparser.service_names")
    def test_database_table_with_known_service_uses_pg_connection_uri(
        self, mock_service_names
    ):
        mock_service_names.return_value = ["srv_test"]
        metadataset = MetaDatabaseTable(
            database_connection=DatabaseConnection(service_name="srv_test")
        )

        self.assertEqual(metadataset.path_as_str, "postgresql://?service=srv_test")

    def test_database_table_without_service_builds_connection_string(self):
        metadataset = MetaDatabaseTable(
            database_connection=DatabaseConnection(
                service_name=None,
                user_name="alice",
                host="localhost",
                port=5432,
                database_name="gis",
            )
        )

        self.assertEqual(
            metadataset.path_as_str, "postgresql://alice@localhost:5432/gis"
        )


class TestSlug(unittest.TestCase):
    """Test MetaDataset.slug."""

    def test_vector_dataset_slug_includes_parent_folder_and_name(self):
        metadataset = MetaVectorDataset(
            name="Parcels", parent_folder_name="Data Folder"
        )

        self.assertEqual(metadataset.slug, "data-folder-parcels")

    def test_database_table_slug_includes_database_and_schema(self):
        metadataset = MetaDatabaseTable(
            name="Roads",
            schema_name="public",
            database_connection=DatabaseConnection(database_name="GIS DB"),
        )

        self.assertEqual(metadataset.slug, "gis-db-public-roads")

    def test_database_table_slug_falls_back_to_service_name(self):
        metadataset = MetaDatabaseTable(
            name="Roads",
            schema_name="public",
            database_connection=DatabaseConnection(
                database_name=None, service_name="srv_test"
            ),
        )

        self.assertEqual(metadataset.slug, "srv_test-public-roads")

    def test_plain_metadataset_slug_is_just_the_name(self):
        metadataset = MetaDataset(name="Just A Name")

        self.assertEqual(metadataset.slug, "just-a-name")


class TestSignature(unittest.TestCase):
    """Test MetaDataset.signature()."""

    def test_deterministic(self):
        metadataset = MetaDataset(name="parcels", crs_name="RGF93")

        self.assertEqual(metadataset.signature(), metadataset.signature())

    def test_different_name_changes_signature(self):
        metadataset_a = MetaDataset(name="parcels")
        metadataset_b = MetaDataset(name="buildings")

        self.assertNotEqual(metadataset_a.signature(), metadataset_b.signature())

    def test_envelope_affects_signature(self):
        """`envelope` is now actually hashed: previously the tuple
        special-case only applied when obj_attribute == 'feature_attributes',
        so any other tuple value (like envelope) fell into a generic
        `else` branch that always raised TypeError (hash() returns an int,
        not a bytes-like object) and was silently swallowed -- two
        metadatasets with different envelopes produced the same signature.
        """
        metadataset_a = MetaDataset(name="parcels", envelope=(0.0, 0.0, 1.0, 1.0))
        metadataset_b = MetaDataset(name="parcels", envelope=(10.0, 10.0, 20.0, 20.0))

        self.assertNotEqual(metadataset_a.signature(), metadataset_b.signature())

    def test_feature_attributes_list_affects_signature(self):
        """feature_attributes (declared as list[AttributeField]) now
        affects the signature: previously the special per-item hashing
        branch only triggered for an actual tuple, so a real-world list
        value fell to the same broken `else` branch as envelope and was
        silently dropped -- two vector datasets with completely different
        field lists produced the same signature.
        """
        metadataset_a = MetaVectorDataset(
            name="parcels",
            feature_attributes=[AttributeField(name="id", data_type="Integer")],
        )
        metadataset_b = MetaVectorDataset(
            name="parcels",
            feature_attributes=[
                AttributeField(name="id", data_type="Integer"),
                AttributeField(name="area", data_type="Real"),
            ],
        )

        self.assertNotEqual(metadataset_a.signature(), metadataset_b.signature())

    def test_feature_attributes_as_an_actual_tuple_does_affect_signature(self):
        """The special per-item branch also works when feature_attributes is
        passed as a real tuple (not the declared list type)."""
        metadataset_a = MetaVectorDataset(
            name="parcels",
            feature_attributes=(AttributeField(name="id", data_type="Integer"),),
        )
        metadataset_b = MetaVectorDataset(
            name="parcels",
            feature_attributes=(AttributeField(name="area", data_type="Real"),),
        )

        self.assertNotEqual(metadataset_a.signature(), metadataset_b.signature())

    def test_dict_valued_attribute_affects_signature(self):
        """A dict-valued attribute is hashed via a sorted key=value
        encoding instead of the previous `hash(frozenset(...))`, which also
        always raised TypeError (hash() returns an int, not a bytes-like
        object) and was silently swallowed. No dataclass field is
        dict-typed today, so this exercises the branch directly via a
        dynamically-added attribute and a custom hashable_attributes.
        """
        metadataset_a = MetaDataset(name="parcels")
        metadataset_a.extra = {"a": 1, "b": 2}
        metadataset_b = MetaDataset(name="parcels")
        metadataset_b.extra = {"a": 1, "b": 3}

        self.assertNotEqual(
            metadataset_a.signature(hashable_attributes=("name", "extra")),
            metadataset_b.signature(hashable_attributes=("name", "extra")),
        )


class TestContentSignature(unittest.TestCase):
    """Test MetaDataset.content_signature()."""

    def test_moved_dataset_keeps_its_content_signature(self):
        metadataset_a = MetaVectorDataset(
            name="parcels", path=Path("/data/a/parcels.shp"), features_objects_count=3
        )
        metadataset_b = MetaVectorDataset(
            name="parcels_2024",
            path=Path("/data/b/parcels_2024.shp"),
            features_objects_count=3,
        )

        self.assertNotEqual(metadataset_a.signature(), metadataset_b.signature())
        self.assertEqual(
            metadataset_a.content_signature(), metadataset_b.content_signature()
        )

    def test_table_in_another_schema_keeps_its_content_signature(self):
        table_a = MetaDatabaseTable(name="parcels", schema_name="staging")
        table_b = MetaDatabaseTable(name="parcels", schema_name="public")

        self.assertEqual(table_a.content_signature(), table_b.content_signature())

    def test_content_change_changes_content_signature(self):
        metadataset_a = MetaVectorDataset(name="parcels", features_objects_count=3)
        metadataset_b = MetaVectorDataset(name="parcels", features_objects_count=4)

        self.assertNotEqual(
            metadataset_a.content_signature(), metadataset_b.content_signature()
        )

    def test_signature_is_unchanged(self):
        """signature() is published to uData: it must not depend on the content one."""
        metadataset = MetaDataset(name="parcels", crs_name="RGF93")

        self.assertNotEqual(metadataset.signature(), metadataset.content_signature())

    def test_flat_database_includes_its_layers(self):
        database_a = MetaDatabaseFlat(
            name="base", layers=[MetaVectorDataset(name="a", features_objects_count=1)]
        )
        database_b = MetaDatabaseFlat(
            name="base", layers=[MetaVectorDataset(name="a", features_objects_count=2)]
        )

        self.assertNotEqual(
            database_a.content_signature(), database_b.content_signature()
        )

    def test_flat_database_layer_renamed_changes_content_signature(self):
        database_a = MetaDatabaseFlat(layers=[MetaVectorDataset(name="a")])
        database_b = MetaDatabaseFlat(layers=[MetaVectorDataset(name="b")])

        self.assertNotEqual(
            database_a.content_signature(), database_b.content_signature()
        )


class TestSchemaSignature(unittest.TestCase):
    """Test MetaVectorDataset.schema_signature."""

    def test_none_when_fields_are_unknown(self):
        self.assertIsNone(MetaVectorDataset(name="parcels").schema_signature)

    def test_content_change_keeps_schema_signature(self):
        fields = [AttributeField(name="id", data_type="Integer")]
        metadataset_a = MetaVectorDataset(
            feature_attributes=fields, features_objects_count=3
        )
        metadataset_b = MetaVectorDataset(
            feature_attributes=fields, features_objects_count=4
        )

        self.assertEqual(metadataset_a.schema_signature, metadataset_b.schema_signature)

    def test_field_type_change_changes_schema_signature(self):
        metadataset_a = MetaVectorDataset(
            feature_attributes=[AttributeField(name="id", data_type="Integer")]
        )
        metadataset_b = MetaVectorDataset(
            feature_attributes=[AttributeField(name="id", data_type="String")]
        )

        self.assertNotEqual(
            metadataset_a.schema_signature, metadataset_b.schema_signature
        )


class TestAsMarkdownDescription(unittest.TestCase):
    """Test MetaDataset.as_markdown_description."""

    def test_includes_dataset_type_and_format(self):
        metadataset = MetaDataset(
            dataset_type="flat_vector", format_gdal_long_name="ESRI Shapefile"
        )

        description = metadataset.as_markdown_description

        self.assertIn("flat_vector", description)
        self.assertIn("ESRI Shapefile", description)

    def test_vector_dataset_includes_feature_attributes_table(self):
        metadataset = MetaVectorDataset(
            geometry_type="Polygon",
            feature_attributes=[AttributeField(name="id", data_type="Integer")],
        )

        description = metadataset.as_markdown_description

        self.assertIn("Polygon", description)
        self.assertIn("Feature attributes", description)
        self.assertIn("| id |", description)

    def test_raster_dataset_includes_image_metadata(self):
        metadataset = MetaRasterDataset(
            bands_count=3, rows_count=100, columns_count=200
        )

        description = metadataset.as_markdown_description

        self.assertIn("Image metadata", description)
        self.assertIn("Bands count | 3", description)


class TestMetaVectorDataset(unittest.TestCase):
    """Test MetaVectorDataset properties."""

    def test_count_feature_attributes(self):
        metadataset = MetaVectorDataset(
            feature_attributes=[
                AttributeField(name="id"),
                AttributeField(name="label"),
            ]
        )

        self.assertEqual(metadataset.count_feature_attributes, 2)

    def test_count_feature_attributes_none_when_unset(self):
        metadataset = MetaVectorDataset(feature_attributes=None)

        self.assertIsNone(metadataset.count_feature_attributes)

    def test_as_markdown_feature_attributes_empty_when_unset(self):
        metadataset = MetaVectorDataset(feature_attributes=None)

        self.assertEqual(metadataset.as_markdown_feature_attributes, "")

    def test_as_markdown_feature_attributes_lists_every_field(self):
        metadataset = MetaVectorDataset(
            feature_attributes=[
                AttributeField(name="id", data_type="Integer", length=10, precision=0),
            ]
        )

        markdown = metadataset.as_markdown_feature_attributes

        self.assertIn("| id | Integer | 10 | 0 |", markdown)
        self.assertNotIn("description", markdown)

    def test_as_markdown_feature_attributes_with_alias_and_description(self):
        metadataset = MetaVectorDataset(
            feature_attributes=[
                AttributeField(
                    name="insee",
                    alias="Code INSEE",
                    data_type="String",
                    description="Code | officiel\ngéographique",
                    length=5,
                    precision=0,
                ),
                AttributeField(name="id", data_type="Integer", length=10, precision=0),
            ]
        )

        markdown = metadataset.as_markdown_feature_attributes

        self.assertIn("| name | alias | description | type |", markdown)
        self.assertIn(
            "| insee | Code INSEE | Code \\| officiel géographique | String | 5 | 0 |",
            markdown,
        )
        self.assertIn("| id |  |  | Integer | 10 | 0 |", markdown)


class TestMetaDatabaseFlat(unittest.TestCase):
    """Test MetaDatabaseFlat properties."""

    def test_cumulated_counts_and_layer_count(self):
        metadataset = MetaDatabaseFlat(
            layers=[
                MetaVectorDataset(
                    feature_attributes=[AttributeField(name="id")],
                    features_objects_count=5,
                ),
                MetaVectorDataset(
                    feature_attributes=[
                        AttributeField(name="id"),
                        AttributeField(name="label"),
                    ],
                    features_objects_count=9,
                ),
            ]
        )

        self.assertEqual(metadataset.count_layers, 2)
        self.assertEqual(metadataset.cumulated_count_feature_attributes, 3)
        self.assertEqual(metadataset.cumulated_count_feature_objects, 14)

    def test_layer_location_names_the_database_and_the_layer(self):
        database = MetaDatabaseFlat(path=Path("/data/base.gpkg"))
        layer = MetaVectorDataset(name="parcels")

        self.assertEqual(
            database.layer_location(layer),
            f"{database.stable_location}#parcels",
        )

    def test_homonym_layers_of_two_databases_differ(self):
        layer = MetaVectorDataset(name="parcels")

        self.assertNotEqual(
            MetaDatabaseFlat(path=Path("/data/a.gpkg")).layer_location(layer),
            MetaDatabaseFlat(path=Path("/data/b.gpkg")).layer_location(layer),
        )

    def test_layer_location_none_without_location_or_name(self):
        self.assertIsNone(
            MetaDatabaseFlat().layer_location(MetaVectorDataset(name="parcels"))
        )
        self.assertIsNone(
            MetaDatabaseFlat(path=Path("/data/base.gpkg")).layer_location(
                MetaVectorDataset()
            )
        )

    def test_none_layers_returns_none_for_every_property(self):
        metadataset = MetaDatabaseFlat(layers=None)

        self.assertIsNone(metadataset.count_layers)
        self.assertIsNone(metadataset.cumulated_count_feature_attributes)
        self.assertIsNone(metadataset.cumulated_count_feature_objects)


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()

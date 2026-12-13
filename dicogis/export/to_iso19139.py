#! python3  # noqa: E265

"""ISO 19139 serializer: one XML metadata file per dataset."""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

import logging
from copy import deepcopy
from typing import TYPE_CHECKING

# 3rd party
from lxml import etree

# project
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.export.catalog_record import CatalogRecord, CatalogRecordSettings


if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date
    from pathlib import Path

    from dicogis.models.metadataset import MetaDataset


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

GCO_NS: str = "http://www.isotc211.org/2005/gco"
GMD_NS: str = "http://www.isotc211.org/2005/gmd"
ISO19139_NAMESPACES: dict[str, str] = {"gco": GCO_NS, "gmd": GMD_NS}

XLINK_HREF: str = "{http://www.w3.org/1999/xlink}href"

_CODELISTS: str = "http://standards.iso.org/iso/19139/resources/gmxCodelists.xml"
_LANGUAGE_CODELIST: str = "http://www.loc.gov/standard/iso639-2/"

_DATA_IDENTIFICATION: str = "gmd:identificationInfo/gmd:MD_DataIdentification"
_CITATION: str = f"{_DATA_IDENTIFICATION}/gmd:citation/gmd:CI_Citation"

# Where each field of the catalog record managed by DicoGIS ends up in a record,
# from its root. Field of CatalogRecord (or group of fields) -> XPath.
ISO19139_FIELDS: dict[str, str] = {
    "contact": "gmd:contact",
    "crs_codes": "gmd:referenceSystemInfo",
    "title": f"{_CITATION}/gmd:title",
    "dates": f"{_CITATION}/gmd:date",
    "abstract": f"{_DATA_IDENTIFICATION}/gmd:abstract",
    "resource_contact": f"{_DATA_IDENTIFICATION}/gmd:pointOfContact",
    "keywords": f"{_DATA_IDENTIFICATION}/gmd:descriptiveKeywords",
    "spatial_representation": f"{_DATA_IDENTIFICATION}/gmd:spatialRepresentationType",
    "language": f"{_DATA_IDENTIFICATION}/gmd:language",
    "topic_category": f"{_DATA_IDENTIFICATION}/gmd:topicCategory",
    "bbox_wgs84": f"{_DATA_IDENTIFICATION}/gmd:extent",
    "original_path": f"{_DATA_IDENTIFICATION}/gmd:supplementalInformation",
    "formats": "gmd:distributionInfo/gmd:MD_Distribution/gmd:distributionFormat",
    "conformities": "gmd:dataQualityInfo",
}

# what never gets created to complete a record: see _find_or_create_parent()
_NEVER_CREATED: frozenset[str] = frozenset(
    {"gmd:identificationInfo", "gmd:MD_DataIdentification"}
)

# Order of the children of the elements fields are added to, from the XSD
# (schemas.opengis.net/iso/19139/20070417/gmd): a valid record must follow it.
ISO19139_SEQUENCES: dict[str, tuple[str, ...]] = {
    "MD_Metadata": (
        "fileIdentifier",
        "language",
        "characterSet",
        "parentIdentifier",
        "hierarchyLevel",
        "hierarchyLevelName",
        "contact",
        "dateStamp",
        "metadataStandardName",
        "metadataStandardVersion",
        "dataSetURI",
        "locale",
        "spatialRepresentationInfo",
        "referenceSystemInfo",
        "metadataExtensionInfo",
        "identificationInfo",
        "contentInfo",
        "distributionInfo",
        "dataQualityInfo",
        "portrayalCatalogueInfo",
        "metadataConstraints",
        "applicationSchemaInfo",
        "metadataMaintenance",
        "series",
        "describes",
        "propertyType",
        "featureType",
        "featureAttribute",
    ),
    "MD_DataIdentification": (
        "citation",
        "abstract",
        "purpose",
        "credit",
        "status",
        "pointOfContact",
        "resourceMaintenance",
        "graphicOverview",
        "resourceFormat",
        "descriptiveKeywords",
        "resourceSpecificUsage",
        "resourceConstraints",
        "aggregationInfo",
        "spatialRepresentationType",
        "spatialResolution",
        "language",
        "characterSet",
        "topicCategory",
        "environmentDescription",
        "extent",
        "supplementalInformation",
    ),
    "CI_Citation": (
        "title",
        "alternateTitle",
        "date",
        "edition",
        "editionDate",
        "identifier",
        "citedResponsibleParty",
        "presentationForm",
        "series",
        "otherCitationDetails",
        "collectiveTitle",
        "ISBN",
        "ISSN",
    ),
    "MD_Distribution": ("distributionFormat", "distributor", "transferOptions"),
}

# ##############################################################################
# ########## Functions #############
# ##################################


def safe_xml_parser() -> etree.XMLParser:
    """Build the parser of the XML files and of what the catalogs answer: they aren't
    trusted enough to have their entities resolved or to reach the network.

    Returns:
        XML parser
    """
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


def is_iso19139_record(root: etree._Element) -> bool:
    """Tell whether a document is an ISO 19139 record, not ISO 19115-3 for instance.

    Args:
        root: root of the document

    Returns:
        True if the root is gmd:MD_Metadata
    """
    return root.tag == _gmd("MD_Metadata")


def _gmd(tag: str) -> str:
    return f"{{{GMD_NS}}}{tag}"


def _gco(tag: str) -> str:
    return f"{{{GCO_NS}}}{tag}"


def _add(parent: etree._Element, *tags: str) -> etree._Element:
    """Add nested gmd elements.

    Args:
        parent: element to add to
        tags: names of the elements, each one in the previous one

    Returns:
        deepest element added
    """
    for tag in tags:
        parent = etree.SubElement(parent, _gmd(tag))
    return parent


def _add_text(parent: etree._Element, tag: str, text: str) -> etree._Element:
    """Add a gmd element holding a character string.

    Args:
        parent: element to add to
        tag: name of the element
        text: text to hold

    Returns:
        element added
    """
    element = _add(parent, tag)
    etree.SubElement(element, _gco("CharacterString")).text = text
    return element


def _add_code(
    parent: etree._Element, tag: str, code_type: str, value: str
) -> etree._Element:
    """Add a gmd element holding a value of an ISO 19139 codelist.

    Args:
        parent: element to add to
        tag: name of the element
        code_type: name of the codelist, which is also the one of the code element
        value: value in the codelist

    Returns:
        element added
    """
    element = _add(parent, tag)
    code = _add(element, code_type)
    code.set("codeList", f"{_CODELISTS}#{code_type}")
    code.set("codeListValue", value)
    code.text = value
    return element


def _add_language(parent: etree._Element, language: str) -> None:
    """Add a language: mandatory for the resource, not only for the metadata.

    Args:
        parent: element to add to
        language: ISO 639-2/B code
    """
    code = _add(parent, "language", "LanguageCode")
    code.set("codeList", _LANGUAGE_CODELIST)
    code.set("codeListValue", language)
    code.text = language


def _add_contact(parent: etree._Element, tag: str, record: CatalogRecord) -> None:
    """Add a point of contact. Its role alone is enough for the XSD.

    Args:
        parent: element to add to: the root for the contact of the metadata, the
            identification section for the one of the resource
        tag: name of the element: "contact" or "pointOfContact"
        record: catalog record
    """
    party = _add(parent, tag, "CI_ResponsibleParty")
    if record.contact_organisation:
        _add_text(party, "organisationName", record.contact_organisation)
    if record.contact_email:
        address = _add(party, "contactInfo", "CI_Contact", "address", "CI_Address")
        _add_text(address, "electronicMailAddress", record.contact_email)
    _add_code(party, "role", "CI_RoleCode", "pointOfContact")


def _add_date(citation: etree._Element, value: date, date_type: str) -> None:
    """Add a date of the resource.

    Args:
        citation: citation to add to
        value: date to add
        date_type: value of the CI_DateTypeCode codelist
    """
    ci_date = _add(citation, "date", "CI_Date")
    etree.SubElement(_add(ci_date, "date"), _gco("Date")).text = value.isoformat()
    _add_code(ci_date, "dateType", "CI_DateTypeCode", date_type)


def _add_citation(identification: etree._Element, record: CatalogRecord) -> None:
    """Add the citation of the resource. Its date is mandatory: declared unknown when
    the dataset doesn't tell, typically a database table.

    Args:
        identification: identification section to add to
        record: catalog record
    """
    citation = _add(identification, "citation", "CI_Citation")
    _add_text(citation, "title", record.title)
    if record.date_created:
        _add_date(citation, record.date_created, "creation")
    if record.date_revised:
        _add_date(citation, record.date_revised, "revision")
    if not record.date_created and not record.date_revised:
        _add(citation, "date").set(_gco("nilReason"), "unknown")


def _add_extent(
    identification: etree._Element, bbox: tuple[float, float, float, float] | None
) -> None:
    """Add the geographic extent of the resource. ISO 19115 requires one for a
    dataset: its bounds are declared unknown when the dataset doesn't tell, without a
    CRS for instance.

    Args:
        identification: identification section to add to
        bbox: (west, south, east, north) in degrees, or None if unknown
    """
    west, south, east, north = bbox or (None, None, None, None)
    box = _add(
        identification,
        "extent",
        "EX_Extent",
        "geographicElement",
        "EX_GeographicBoundingBox",
    )
    for tag, value in (
        ("westBoundLongitude", west),
        ("eastBoundLongitude", east),
        ("southBoundLatitude", south),
        ("northBoundLatitude", north),
    ):
        bound = _add(box, tag)
        if value is None:
            bound.set(_gco("nilReason"), "unknown")
        else:
            etree.SubElement(bound, _gco("Decimal")).text = str(value)


def _add_identification(root: etree._Element, record: CatalogRecord) -> None:
    """Add the section describing the resource itself.

    Args:
        root: root of the record
        record: catalog record
    """
    identification = _add(root, "identificationInfo", "MD_DataIdentification")
    _add_citation(identification, record)
    _add_text(identification, "abstract", record.abstract)
    # optional in ISO 19115, unlike the contact of the metadata: only when there's
    # someone to point at. Catalogs show it as the contact of the dataset.
    if record.contact_organisation or record.contact_email:
        _add_contact(identification, "pointOfContact", record)
    if record.keywords:
        keywords = _add(identification, "descriptiveKeywords", "MD_Keywords")
        for keyword in record.keywords:
            _add_text(keywords, "keyword", keyword)
    _add_code(
        identification,
        "spatialRepresentationType",
        "MD_SpatialRepresentationTypeCode",
        record.spatial_representation,
    )
    _add_language(identification, record.language)
    if record.topic_category:
        # an enumeration, not a codelist: no codeList attribute
        _add(
            identification, "topicCategory", "MD_TopicCategoryCode"
        ).text = record.topic_category
    _add_extent(identification, record.bbox_wgs84)
    if record.original_path:
        _add_text(identification, "supplementalInformation", record.original_path)


def record_to_iso19139(record: CatalogRecord) -> etree._Element:
    """Build the ISO 19139 document of a catalog record.

    Args:
        record: catalog record

    Returns:
        root element (gmd:MD_Metadata). Its children and the ones of the elements in
        ISO19139_SEQUENCES come in the order of the XSD.
    """
    root = etree.Element(_gmd("MD_Metadata"), nsmap=ISO19139_NAMESPACES)
    _add_text(root, "fileIdentifier", record.identifier)
    _add_language(root, record.language)
    _add_code(root, "characterSet", "MD_CharacterSetCode", "utf8")
    _add_code(root, "hierarchyLevel", "MD_ScopeCode", "dataset")
    _add_contact(root, "contact", record)
    date_stamp = _add(root, "dateStamp")
    etree.SubElement(date_stamp, _gco("Date")).text = record.metadata_date.isoformat()
    _add_text(root, "metadataStandardName", "ISO 19115:2003/19139")
    _add_text(root, "metadataStandardVersion", "1.0")
    for crs_code in record.crs_codes:
        identifier = _add(
            root,
            "referenceSystemInfo",
            "MD_ReferenceSystem",
            "referenceSystemIdentifier",
            "RS_Identifier",
        )
        _add_text(identifier, "code", crs_code)
    _add_identification(root, record)
    if record.formats:
        distribution = _add(root, "distributionInfo", "MD_Distribution")
        for format_name in record.formats:
            md_format = _add(distribution, "distributionFormat", "MD_Format")
            _add_text(md_format, "name", format_name)
            # mandatory, and GDAL doesn't tell the version of a format
            _add(md_format, "version").set(_gco("nilReason"), "unknown")
    if record.conformities:
        _add_conformities(root, record)
    return root


def _add_conformities(root: etree._Element, record: CatalogRecord) -> None:
    """Add a report of conformity to each schema the dataset follows.

    The dataset is recognized from the names of its fields, its values unchecked:
    the result is declared unknown rather than passed, the share of the fields found
    given in the explanation.

    Args:
        root: root of the record
        record: catalog record
    """
    quality = _add(root, "dataQualityInfo", "DQ_DataQuality")
    _add_code(_add(quality, "scope", "DQ_Scope"), "level", "MD_ScopeCode", "dataset")
    for conformity in record.conformities:
        result = _add(
            quality, "report", "DQ_DomainConsistency", "result", "DQ_ConformanceResult"
        )
        citation = _add(result, "specification", "CI_Citation")
        _add_text(citation, "title", conformity.title)
        # mandatory, and the reference doesn't tell the date of a schema
        _add(citation, "date").set(_gco("nilReason"), "unknown")
        if conformity.version:
            _add_text(citation, "edition", conformity.version)
        _add_text(citation, "otherCitationDetails", conformity.url)
        _add_text(result, "explanation", conformity.explanation)
        _add(result, "pass").set(_gco("nilReason"), "unknown")


def _local_name(element: etree._Element) -> str:
    """Get the name of an element, without its namespace.

    Args:
        element: element to name

    Returns:
        local name
    """
    return etree.QName(element).localname


def _is_filled(element: etree._Element) -> bool:
    """Tell whether an element holds a value, whatever the way it's written: character
    string, anchor, localised strings, codelist value, reference to another record.
    An element with only a gco:nilReason, or nothing, is empty.

    Args:
        element: element to check

    Returns:
        True if it holds a value
    """
    for node in element.iter(etree.Element):
        if node.text and node.text.strip():
            return True
        if node.get("codeListValue") or node.get(XLINK_HREF):
            return True
    return False


def _insert_in_sequence(parent: etree._Element, new_child: etree._Element) -> None:
    """Add an element at the place the XSD expects it among its siblings.

    Args:
        parent: element to add to
        new_child: element to add, after its possible namesakes
    """
    sequence = ISO19139_SEQUENCES.get(_local_name(parent))
    if sequence is None:
        parent.append(new_child)
        return

    rank = sequence.index(_local_name(new_child))
    for index, sibling in enumerate(parent):
        if not isinstance(sibling.tag, str):
            continue
        sibling_name = _local_name(sibling)
        if sibling_name in sequence and sequence.index(sibling_name) > rank:
            parent.insert(index, new_child)
            return
    parent.append(new_child)


def _find_or_create_parent(
    root: etree._Element, field_path: str
) -> etree._Element | None:
    """Get the element holding a field, creating what's missing on the way.

    Never creates the description of the resource: its absence tells a record of
    another kind, a service for instance, not a missing value.

    Args:
        root: root of the record
        field_path: XPath of the field, from the root

    Returns:
        parent of the field, or None if the record has no place for it
    """
    current = root
    for step in field_path.split("/")[:-1]:
        child = current.find(step, ISO19139_NAMESPACES)
        if child is None:
            if step in _NEVER_CREATED:
                return None
            child = etree.Element(_gmd(step.removeprefix("gmd:")))
            _insert_in_sequence(current, child)
        current = child
    return current


def complete_record(
    remote: etree._Element,
    local: etree._Element,
    fields: Mapping[str, str] = ISO19139_FIELDS,
) -> tuple[etree._Element, list[str]]:
    """Fill the empty fields of a record with the values of another one.

    What the record already holds is left as is, whoever wrote it.

    Args:
        remote: record to complete, changed in place
        local: record holding the values to add
        fields: fields to look at: name -> XPath from the root

    Raises:
        ValueError: if the record to complete isn't an ISO 19139 one

    Returns:
        completed record, names of the fields added
    """
    if not is_iso19139_record(remote):
        raise ValueError(
            f"Not an ISO 19139 record: its root is {etree.QName(remote).text}."
        )

    added_fields: list[str] = []
    for field_name, field_path in fields.items():
        existing = remote.findall(field_path, ISO19139_NAMESPACES)
        if any(_is_filled(element) for element in existing):
            continue
        new_values = [
            element
            for element in local.findall(field_path, ISO19139_NAMESPACES)
            if _is_filled(element)
        ]
        if not new_values:
            continue
        parent = _find_or_create_parent(remote, field_path)
        if parent is None:
            continue

        for element in existing:
            element.getparent().remove(element)
        for element in new_values:
            _insert_in_sequence(parent, deepcopy(element))
        added_fields.append(field_name)

    return remote, added_fields


# ##############################################################################
# ########## Classes ###############
# ##################################


class MetadatasetSerializerIso19139(MetadatasetSerializerBase):
    """Export to ISO 19139 XML files."""

    def __init__(
        self,
        # custom
        settings: CatalogRecordSettings | None = None,
        # inherited
        localized_strings: dict | None = None,
        output_path: Path | None = None,
        opt_size_prettify: bool = True,
    ) -> None:
        """Store metadata into ISO 19139 XML files.

        Args:
            settings: settings of the records. Defaults to the ones of the environment.
            localized_strings: localized texts
            output_path: folder where to write the files, created if needed
            opt_size_prettify: option to prettify size in octets

        Raises:
            ValueError: if output_path is not set
        """
        if output_path is None:
            raise ValueError(
                "output_path is required to serialize metadatasets as ISO 19139 files."
            )
        output_path.mkdir(parents=True, exist_ok=True)
        self.settings = settings or CatalogRecordSettings.from_environment()
        if not self.settings.contact_organisation and not self.settings.contact_email:
            logger.warning(
                "No contact set for the metadata records: gmd:contact only holds its "
                "role and the datasets get no point of contact. Set "
                "DICOGIS_ISO_CONTACT_ORGANISATION and DICOGIS_ISO_CONTACT_EMAIL to "
                "fill them."
            )
        if not self.settings.topic_category:
            logger.warning(
                "No topic category set for the metadata records: ISO 19115 requires "
                "one for a dataset, and catalogs checking it, like GeoNetwork, refuse "
                "the records when asked to reject the invalid ones. Set "
                "DICOGIS_ISO_TOPIC_CATEGORY to fill it."
            )

        super().__init__(
            localized_strings=localized_strings,
            opt_size_prettify=opt_size_prettify,
            output_path=output_path,
        )

    def serialize_metadaset(self, metadataset: MetaDataset) -> Path | None:
        """Serialize input metadataset as an XML file stored in output_path.

        A dataset that couldn't even be opened makes no record: it would have nothing
        to tell a catalog. Not based on `processing_succeeded`, which is also False for
        a readable dataset, because of an empty layer of a database for example.

        Args:
            metadataset: metadataset to serialize

        Returns:
            path to the generated file, or None if the dataset couldn't be read
        """
        self.enrich(metadataset)
        if metadataset.format_gdal_short_name is None:
            logger.warning(
                f"Dataset {metadataset.name} couldn't be read: no ISO 19139 record for "
                f"it. Trace: {metadataset.processing_error_msg}"
            )
            return None

        root = record_to_iso19139(
            CatalogRecord.from_metadataset(metadataset, self.settings)
        )
        output_filepath = self.output_path.joinpath(
            self.unique_output_filename(metadataset.name, ".xml")
        )
        etree.ElementTree(root).write(
            str(output_filepath),
            encoding="UTF-8",
            xml_declaration=True,
            pretty_print=True,
        )
        logger.debug(
            f"Metadataset {metadataset.name} serialized into ISO 19139 file "
            f"{output_filepath}"
        )
        return output_filepath

# {{ title }} - Documentation

> **Description:** {{ description }}  
> **Author and contributors:** {{ author }}  
> **Last released version:** {{ release }}  
> **Documented version:** {{ version }}  
> **Source code:** {{ repo_url }}  
> **License:** {{ license }}  
> **Last documentation build:** {{ date_update }}

----

```{figure} ./static/img/dicogis_gui_files_light.png
:align: center
:figclass: only-light
_DicoGIS GUI_
```

```{figure} ./static/img/dicogis_gui_files_dark.png
:align: center
:figclass: only-dark
_DicoGIS GUI_
```

## What is it?

A self-porting utility that lists the geospatial datasets of a folder tree or of PostGIS databases, and describes them with their technical metadata. Features:

- supports the main GIS file formats ([list](./usage/inventory_files.md#formats)) and PostGIS databases, through `pg_service.conf`
- serializes results as an Excel workbook (`.xlsx`), JSON files or ISO 19139 XML files
- describes the fields from a [reference of recurring attributes](./usage/reference_attributes.md) (INSEE code, SIREN...) and recognizes the datasets following a published schema
- tracks the changes between two inventories (experimental, see [settings](./usage/settings.md#tracking-of-the-datasets-experimental))
- publishes metadata to a [uData](https://github.com/opendatateam/udata) catalog (the one behind <https://www.data.gouv.fr>) or to a [GeoNetwork](https://geonetwork-opensource.org/) 4.4 catalog
- usable through a minimalist graphical interface (GUI) or as command-line (CLI)
- open source (Apache 2)
- free to use, not to develop/test/document ([sponsorhips and tips welcome!](./misc/funding.md))
- relies on GDAL/OGR to read data (no reinvented wheel here)
- compatible with various operating systems (official support for Ubuntu LTS and Windows)
- embraces the [KISS principle](https://en.wikipedia.org/wiki/KISS_principle)

### Use cases

- quick and dirty lookup on data sources (audit...)
- simple knowledge sharing about GIS data
- creating an appendix to a deliverable (study, atlas...) containing geographic data
- publish metadata to a catalog
- starter kit for data governance policy

## Try it

Standalone executables embed GDAL, nothing else to install:

1. Go to the [latest releases on GitHub](https://github.com/Guts/DicoGIS/releases/latest)
1. Below `Assets` dropdown, download the flavor you want: CLI (command-line) or GUI (graphical), `.exe` for Windows, `.bin` for Linux
1. Give it permission to run:
    - `chmod +x DicoGIS-*.bin` on Linux
    - tell Windows it's safe (if you think so ;) )
1. Run it

DicoGIS is also published on [PyPI](https://pypi.org/project/dicogis/) and as a [container image](https://github.com/Guts/DicoGIS/pkgs/container/dicogis): see [installation](./usage/installation.md).

## Like it ? Fund it

```{include} misc/_fund_section.md

```

Thanks and look at the previous [sponsors](./misc/funding.md#sponsors).

## Blog posts

About the first versions:

- [DicoGIS : le dictionnaire de données SIG](https://geotribu.fr/dicogis/) (Geotribu, 2014, French)
- [DicoGIS: el diccionario de datos GIS](https://mappinggis.com/2014/10/dicogis-el-diccionario-de-datos-gis/) (MappingGIS, 2014, Spanish)

----

## Table of contents

```{toctree}
---
maxdepth: 1
caption: Get started
---
usage/installation
usage/quickstart
```

```{toctree}
---
maxdepth: 1
caption: Guides
---
usage/inventory_files
usage/inventory_postgis
usage/gui
usage/publish_udata
usage/publish_geonetwork
usage/reference_attributes
```

```{toctree}
---
maxdepth: 1
caption: Reference
---
usage/cli
usage/settings
usage/metadata
usage/outputs
```

```{toctree}
---
maxdepth: 1
caption: About
---
misc/compatibility
misc/funding
misc/credits
```

----

## Contribute

```{toctree}
---
maxdepth: 1
caption: Contribute
---
development/contribute
development/environment
development/architecture
development/database
development/tests
development/documentation
development/translation
development/packaging
development/releasing
Code documentation <_apidoc/modules>
```

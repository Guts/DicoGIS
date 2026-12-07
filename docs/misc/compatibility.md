# Platform compatibility

What the releases are built on and the CI tests, for DicoGIS {{ release }}.

## Standalone executables

The executables of the [releases](https://github.com/Guts/DicoGIS/releases/latest) embed Python 3.14 and GDAL 3.11, nothing else to install:

| Platform | Built on                   | Supported                       |
| :------- | :------------------------- | :------------------------------ |
| Windows  | Windows Server (GitHub CI) | Windows 10 and 11, 64 bits      |
| Linux    | Ubuntu 24.04 (GitHub CI)   | Ubuntu 24.04 and later, 64 bits |

The Linux executable depends on the version of the C library of the system it was built on: an older distribution may refuse to run it. Install the Python package there.

## Python package

| Component | Versions                                                                  |
| :-------- | :------------------------------------------------------------------------ |
| Python    | 3.11 to 3.14 (CPython), tested on Ubuntu 24.04 and Windows                |
| GDAL      | 3.5 or later, with Python bindings matching the library; tested with 3.11 |
| PyQt6     | 6.11 or 6.12, for the GUI only (`gui` extra)                              |
| PostGIS   | tested with PostgreSQL 18 and PostGIS 3.6                                 |

macOS isn't tested: the package should work there with a GDAL installed by other means (Homebrew, conda), without guarantee.

## Container image

The `dicogis-cli` image is based on the official GDAL image `ghcr.io/osgeo/gdal:ubuntu-small-3.11.0`, for `linux/amd64`. See [installation](../usage/installation.md).

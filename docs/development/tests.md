# Tests

To run tests, the project needs to set up:

- a folder tree with various geospatial formats
- a PostGIS database
- a uData instance to run publish operations

Commands below are meant to be used on Linux Bash but can be adapted to your own operating system.

## System requirements

- Git
- Docker >= 22
- DicoGIS locally cloned

## Testing setup

1. Set up a [development environment](./environment.md)
2. Install data fixtures:

    ```sh
    git clone --depth=1 https://github.com/qgis/QGIS-Training-Data.git ./tests/fixtures/qgisdata
    python -m pip install -U gisdata -t ./tests/fixtures
    ```

3. Launch full composition (PostGIS + uData):

    ```sh
    docker compose -f "tests/container/docker-compose.dev.yml" up -d --build
    ```

It's also possible to launch only PostGIS container:

```sh
docker compose -f "tests/container/docker-compose.dev.yml" up -d --build 'postgis'
```

The PostGIS tests (`tests/test_georeader_postgis.py`) load their own data: the shapefiles of gisdata, and [`tests/fixtures/database/scenarios.sql`](../../tests/fixtures/database/scenarios.sql), one relation per case a reader must handle (empty table, no SRID, SRID outside EPSG, 3D, curves, views, a table of the `public` schema, a generated table of 5,000 points...), removed afterwards. To test a new case, add a relation there and its expected result in `EXPECTED_SCENARIOS`. The logic of the reader, table after table, is also tested without a database on in-memory OGR layers (`tests/test_georeader_postgis_layers.py`), on Windows too.

CI uses the same PostGIS image as the composition: change both together.

## Try it out

### Inventory

On files:

```sh
dicogis-cli inventory --verbose --input-folder tests/fixtures
```

On PostGIS:

```sh
PGSERVICEFILE="./tests/fixtures/database/pg_service.conf"  dicogis-cli inventory --verbose --pg-services dicogis_test
```

:::{tip}
You can also connect to the database through QGIS during the container life cycle:

1. Recommended: create a QGIS profile dedicated to DicoGIS:

    ```sh
    qgis --profile dicogis
    ```

1. In QGIS settings, add an environment variable `PGSERVICEFILE` pointing to the file under `tests/fixtures/database/pg_service.conf`:

    ![QGIS - PGSERVICEFILE variable](../static/img/qgis_config_env-vars_pgservicefile_dicogis_tests.png)

1. Restart QGIS
1. Create a connection with the following fields:

    ![QGIS - PosgreSQL connection for DicoGIS testing](../static/img/qgis_postgis_connection_dicogis.png)

1. You can interact with the database:

    ![QGIS - PostgreSQL connection for DicoGIS listing](../static/img/qgis_postgis_connection_dicogis_listing.png)
:::

### Publish

1. Run an inventory with udata output:

    ```bash
    PGSERVICEFILE="./tests/fixtures/database/pg_service.conf" dicogis-cli inventory --language FR --output-format udata --pg-services dicogis_test --output-path ./tests/fixtures/tmp/udata
    ```

1. Publish it to the local instance:

    ```sh
    dicogis-cli publish --input-folder ./tests/fixtures/tmp/udata --udata-organization-id OOOOOOOOOOOOOOOO --udata-api-url-base http://localhost:7010/api/ --udata-api-key XXXXXXXXXXXXXXXXX
    ```

## Run tests suite

```sh
pytest
```

`tests/test_packaging.py` expects the compiled translations (`.qm`), see [translations](./translation.md).

`tests/qgis/` is only collected in a Python environment with QGIS, where it runs DicoGIS within a `QgsApplication`, as the QGIS plugin does. In the `qgis/qgis` container image:

```sh
docker run --rm -v "$PWD:/src" -w /src -e QT_QPA_PLATFORM=offscreen qgis/qgis:4.4 \
  sh -c 'python3 -m pip install --break-system-packages -e .[test] && python3 -m pytest -o addopts="" tests/qgis'
```

## Publish CI tests

Two separate CI checks cover uData publication:

- `tests/test_cli_publish_udata.py` (run as part of the regular `pytest` suite): exercises
  `dicogis-cli publish`'s logic against a mocked uData HTTP API (using the `responses`
  library), so it runs fast without any real infrastructure.
- [`.github/workflows/tester_udata_publish.yml`](../../.github/workflows/tester_udata_publish.yml): a real end-to-end integration test against uData's current major version (17.x). It builds a minimal, version-pinned uData image from `udata/system` (see `tests/container/udata-pinned/`, since the `udata/udata:latest` Docker Hub image doesn't reliably expose which `udata` release it bundles), boots it with MongoDB and Redis (`tests/container/docker-compose.ci-udata.yml`), bootstraps an admin user and API token, then runs a real `dicogis-cli inventory --output-format udata` + `dicogis-cli publish` and checks the dataset actually appears in the instance.

GeoNetwork publication is covered the same way:

- `tests/test_publishing_geonetwork.py` and `tests/test_cli_publish_geonetwork.py` (regular `pytest` suite) exercise the publication against fake HTTP clients.
- [`.github/workflows/tester_geonetwork_publish.yml`](../../.github/workflows/tester_geonetwork_publish.yml) boots a GeoNetwork 4.4 with its Elasticsearch (`tests/container/docker-compose.ci-geonetwork.yml`), runs the scenarios of `tests/integration/test_geonetwork_publish.py`, then a real `dicogis-cli inventory --output-format iso19139` + `dicogis-cli publish --geonetwork-reject-if-invalid`. The DataCite and DCAT-AP HVD Schematron rules of the catalog are made report only first (`tests/fixtures/geonetwork_setup.py`): required on a fresh GeoNetwork, they would refuse every record, see [Publishing to GeoNetwork](../usage/publish_geonetwork.md#validity).

To run the scenarios locally, against a throwaway catalog only, since they change its configuration:

```sh
docker compose -f tests/container/docker-compose.ci-geonetwork.yml up -d --wait --wait-timeout 420
DICOGIS_TEST_GEONETWORK_URL=http://localhost:8080/geonetwork pytest -o addopts="" -p no:pytest-qt tests/integration/test_geonetwork_publish.py
```

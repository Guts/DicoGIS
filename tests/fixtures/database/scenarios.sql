-- Scenarios of the PostGIS tests: one relation per case a reader must handle.
-- Loaded before the tests by tests/conftest.py (fixture pg_scenarios), in the schema
-- dicogis_scenarios, dropped afterwards; the relations of other schemas (public,
-- spatial_ref_sys) are named scenario_* / 990001 and removed too.
-- Deterministic: random() is seeded.

-- a connection left open on these relations fails the load instead of hanging it
SET lock_timeout = '30s';

DROP SCHEMA IF EXISTS dicogis_scenarios CASCADE;
DROP TABLE IF EXISTS public.scenario_public_points;
DELETE FROM spatial_ref_sys WHERE srid = 990001;
CREATE SCHEMA dicogis_scenarios;

-- empty table, but with a structure: a reader went wrong after the first one
CREATE TABLE dicogis_scenarios.empty_points (
    id serial PRIMARY KEY,
    label text,
    geom geometry(Point, 4326)
);

-- the reference case: typed attributes, EPSG:4326
CREATE TABLE dicogis_scenarios.points_4326 (
    id serial PRIMARY KEY,
    name text,
    population integer,
    area_km2 double precision,
    created date,
    active boolean,
    geom geometry(Point, 4326)
);
INSERT INTO dicogis_scenarios.points_4326 (name, population, area_km2, created, active, geom)
VALUES
    ('Montpellier', 302454, 56.88, '2024-01-01', true, ST_SetSRID(ST_MakePoint(3.8767, 43.6112), 4326)),
    ('Sète', 44558, 24.21, '2023-06-15', true, ST_SetSRID(ST_MakePoint(3.6969, 43.4028), 4326)),
    ('Lodève', 7363, 22.63, NULL, false, ST_SetSRID(ST_MakePoint(3.3197, 43.7317), 4326));
COMMENT ON TABLE dicogis_scenarios.points_4326 IS 'Cities; a comment with ''quotes'', a semicolon and
a new line.';
COMMENT ON COLUMN dicogis_scenarios.points_4326.population IS 'Number of inhabitants.';

-- projected CRS
CREATE TABLE dicogis_scenarios.lines_2154 (
    id serial PRIMARY KEY,
    geom geometry(LineString, 2154)
);
INSERT INTO dicogis_scenarios.lines_2154 (geom)
VALUES (ST_GeomFromText('LINESTRING(770000 6280000, 771000 6281000)', 2154));

-- no SRID at all
CREATE TABLE dicogis_scenarios.polygons_no_srid (
    id serial PRIMARY KEY,
    geom geometry(Polygon)
);
INSERT INTO dicogis_scenarios.polygons_no_srid (geom)
VALUES (ST_GeomFromText('POLYGON((0 0, 0 10, 10 10, 10 0, 0 0))'));

-- SRID outside the EPSG registry
INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, proj4text, srtext)
VALUES (
    990001, 'DICOGIS', 990001,
    '+proj=tmerc +lat_0=0 +lon_0=3 +k=1 +x_0=500000 +y_0=0 +ellps=GRS80 +units=m +no_defs',
    'PROJCS["DicoGIS test TM",GEOGCS["GRS 1980",DATUM["unknown",SPHEROID["GRS80",6378137,298.257222101]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",3],PARAMETER["scale_factor",1],PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]'
);
CREATE TABLE dicogis_scenarios.points_custom_srid (
    id serial PRIMARY KEY,
    geom geometry(Point, 990001)
);
INSERT INTO dicogis_scenarios.points_custom_srid (geom)
VALUES (ST_SetSRID(ST_MakePoint(500000, 4800000), 990001));

-- 3D
CREATE TABLE dicogis_scenarios.points_3d (
    id serial PRIMARY KEY,
    geom geometry(PointZ, 4326)
);
INSERT INTO dicogis_scenarios.points_3d (geom)
VALUES (ST_GeomFromText('POINT Z(3.88 43.61 27.5)', 4326));

-- curves
CREATE TABLE dicogis_scenarios.curves (
    id serial PRIMARY KEY,
    geom geometry(CurvePolygon, 4326)
);
INSERT INTO dicogis_scenarios.curves (geom)
VALUES (ST_GeomFromText('CURVEPOLYGON(CIRCULARSTRING(0 0, 4 0, 4 4, 0 4, 0 0))', 4326));

-- generic geometry column, mixed types
CREATE TABLE dicogis_scenarios.mixed_geometries (
    id serial PRIMARY KEY,
    geom geometry
);
INSERT INTO dicogis_scenarios.mixed_geometries (geom)
VALUES
    (ST_GeomFromText('POINT(1 1)', 4326)),
    (ST_GeomFromText('LINESTRING(0 0, 1 1)', 4326));

-- two geometry columns: GDAL makes a layer of each, named table(column)
CREATE TABLE dicogis_scenarios.two_geometries (
    id serial PRIMARY KEY,
    centroid geometry(Point, 4326),
    outline geometry(Polygon, 4326)
);
INSERT INTO dicogis_scenarios.two_geometries (centroid, outline)
VALUES (
    ST_GeomFromText('POINT(5 5)', 4326),
    ST_GeomFromText('POLYGON((0 0, 0 10, 10 10, 10 0, 0 0))', 4326)
);
COMMENT ON TABLE dicogis_scenarios.two_geometries IS 'Two geometry columns.';

-- name with uppercase, space and accent
CREATE TABLE dicogis_scenarios."Réseau Routier" (
    id serial PRIMARY KEY,
    geom geometry(LineString, 4326)
);
INSERT INTO dicogis_scenarios."Réseau Routier" (geom)
VALUES (ST_GeomFromText('LINESTRING(3.8 43.6, 3.9 43.7)', 4326));

-- views
CREATE VIEW dicogis_scenarios.v_active_points AS
    SELECT id, name, geom FROM dicogis_scenarios.points_4326 WHERE active;
COMMENT ON VIEW dicogis_scenarios.v_active_points IS 'Active cities.';
CREATE MATERIALIZED VIEW dicogis_scenarios.mv_big_points AS
    SELECT id, geom FROM dicogis_scenarios.points_4326;

-- no geometry: not a geographic table
CREATE TABLE dicogis_scenarios.no_geometry (
    id serial PRIMARY KEY,
    label text
);
INSERT INTO dicogis_scenarios.no_geometry (label) VALUES ('not listed');

-- volume, generated: seeded, the same on every run
SELECT setseed(0.42);
CREATE TABLE dicogis_scenarios.generated_points AS
    SELECT
        g AS id,
        'point ' || g AS label,
        round((random() * 1000)::numeric, 2)::double precision AS value,
        ST_SetSRID(ST_MakePoint(3 + random(), 43 + random()), 4326)::geometry(Point, 4326) AS geom
    FROM generate_series(1, 5000) AS g;

-- a table of the public schema: GDAL names it without its schema
CREATE TABLE public.scenario_public_points (
    id serial PRIMARY KEY,
    geom geometry(Point, 4326)
);
INSERT INTO public.scenario_public_points (geom)
VALUES (ST_SetSRID(ST_MakePoint(2.35, 48.85), 4326));
COMMENT ON TABLE public.scenario_public_points IS 'A table of the public schema.';

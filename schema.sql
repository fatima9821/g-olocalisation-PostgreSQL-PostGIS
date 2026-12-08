-- Exécuté automatiquement au premier démarrage du conteneur
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS restaurants (
    id          BIGINT PRIMARY KEY,          -- identifiant OpenStreetMap
    nom         TEXT NOT NULL,
    cuisine     TEXT,
    adresse     TEXT,
    code_postal TEXT,
    ville       TEXT DEFAULT 'Paris',
    telephone   TEXT,
    site_web    TEXT,
    horaires    TEXT,
    geom        geography(Point, 4326) NOT NULL,
    -- recherche texte (bonus) : nom + cuisine, dictionnaire français
    recherche   tsvector GENERATED ALWAYS AS (
                  to_tsvector('french', coalesce(nom,'') || ' ' || coalesce(cuisine,''))
                ) STORED
);

-- Index spatial (requêtes de rayon / zone)
CREATE INDEX IF NOT EXISTS idx_restaurants_geom ON restaurants USING GIST (geom);
-- Index plein texte
CREATE INDEX IF NOT EXISTS idx_restaurants_recherche ON restaurants USING GIN (recherche);
-- Index filtre cuisine
CREATE INDEX IF NOT EXISTS idx_restaurants_cuisine ON restaurants (cuisine);
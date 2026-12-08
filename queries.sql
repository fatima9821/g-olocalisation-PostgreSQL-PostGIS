-- =====================================================================
-- Rappel : dans ST_MakePoint(longitude, latitude), la longitude vient en premier.
-- =====================================================================


-- 1. COMPTER LES RESTAURANTS
-- count(*) compte toutes les lignes de la table.
SELECT count(*) FROM restaurants;


-- 2. RESTAURANTS À MOINS DE 500 M DE NOTRE-DAME
SELECT nom, cuisine,
       -- ST_Distance calcule la distance en mètres entre le restaurant et Notre-Dame
       -- round() l'arrondit à l'unité
       round(ST_Distance(geom, ST_MakePoint(2.3499, 48.8530)::geography)) AS distance_m
FROM restaurants
-- ST_DWithin garde uniquement les restaurants dans le rayon de 500 mètres
-- (utilise l'index spatial GiST, donc rapide)
WHERE ST_DWithin(geom, ST_MakePoint(2.3499, 48.8530)::geography, 500)
ORDER BY distance_m   -- du plus proche au plus loin
LIMIT 20;             -- on garde les 20 premiers


-- 3. LES 5 RESTAURANTS LES PLUS PROCHES DE LA TOUR EIFFEL
SELECT nom, cuisine,
       round(ST_Distance(geom, ST_MakePoint(2.2945, 48.8584)::geography)) AS distance_m
FROM restaurants
-- L'opérateur <-> calcule la distance au point ; avec l'index GiST,
-- la base trouve les plus proches sans comparer tous les restaurants
ORDER BY geom <-> ST_MakePoint(2.2945, 48.8584)::geography
LIMIT 5;


-- 4. RESTAURANTS D'UN ARRONDISSEMENT (via le code postal)
-- 75005 = 5e arrondissement
SELECT nom, cuisine, adresse FROM restaurants WHERE code_postal = '75005' LIMIT 20;


-- 5. TYPES DE CUISINE LES PLUS FRÉQUENTS
SELECT cuisine, count(*) AS nb      -- nombre de restaurants par cuisine
FROM restaurants
WHERE cuisine IS NOT NULL           -- on ignore ceux sans cuisine renseignée
GROUP BY cuisine                    -- on regroupe les lignes par cuisine
ORDER BY nb DESC                    -- du plus fréquent au moins fréquent
LIMIT 10;


-- 6. RECHERCHE TEXTE + POSITION : "PIZZA" À MOINS DE 1 KM DE NOTRE-DAME
SELECT nom, cuisine
FROM restaurants
-- websearch_to_tsquery transforme le mot "pizza" en requête de recherche (règles du français)
-- @@ signifie "correspond à" : la colonne "recherche" (nom + cuisine en mots) contient ce mot
WHERE recherche @@ websearch_to_tsquery('french', 'pizza')
  -- ET le restaurant est à moins de 1000 mètres : on combine texte et position
  AND ST_DWithin(geom, ST_MakePoint(2.3499, 48.8530)::geography, 1000)
LIMIT 20;


-- 7. PROUVER QUE L'INDEX SPATIAL EST UTILISÉ
-- EXPLAIN ANALYZE exécute la requête et montre COMMENT la base l'a exécutée.
-- Cherchez "idx_restaurants_geom" dans le résultat.
-- Si vous voyez "Seq Scan" (table lue en entier, fréquent sur une petite table),
-- tapez d'abord : SET enable_seqscan = off;
EXPLAIN ANALYZE
SELECT nom FROM restaurants
WHERE ST_DWithin(geom, ST_MakePoint(2.3499, 48.8530)::geography, 500);
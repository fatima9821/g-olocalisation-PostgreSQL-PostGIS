"""
Importe les restaurants de Paris depuis OpenStreetMap (API Overpass) dans PostgreSQL.

RÉSUMÉ DU SCRIPT (à dire à l'oral) :
  1. telecharger()  : récupère les restaurants (fichier local ou API Overpass)
  2. transformer()  : garde les infos utiles et nettoie les données
  3. inserer()      : écrit les restaurants dans la table PostgreSQL "restaurants"
"""
import json   # lire et écrire des fichiers JSON
import os     # vérifier si un fichier existe
import time   # faire des pauses entre deux essais

import requests                          # envoyer des requêtes HTTP à l'API Overpass
import psycopg2                          # se connecter à PostgreSQL depuis Python
from psycopg2.extras import execute_values  # insérer plusieurs lignes d'un coup

# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------

# Paramètres de connexion à la base lancée par Docker (voir docker-compose.yml)
DB = dict(host="localhost", port=5432, user="resto", password="resto", dbname="restos")

# Fichier local qui sert de "cache" : si il existe, on ne retélécharge rien
CACHE = "restos_paris.json"

# En-têtes HTTP : Overpass refuse les requêtes sans User-Agent (erreur 406)
HEADERS = {
    "User-Agent": "restos-paris-mini-projet/1.0 (projet etudiant)",
    "Accept": "application/json",
}

# Serveurs Overpass : si l'un est saturé (erreur 502), on essaie le suivant
MIROIRS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Paris est découpé en 9 zones (grille 3x3) pour envoyer des requêtes plus légères.
# Chaque zone est un rectangle : (sud, ouest, nord, est), en latitude/longitude.
S, W, N, E = 48.8155, 2.2242, 48.9022, 2.4699   # rectangle qui englobe Paris
ZONES = []
for i in range(3):          # i = ligne de la grille (du sud vers le nord)
    for j in range(3):      # j = colonne de la grille (de l'ouest vers l'est)
        ZONES.append((
            S + i * (N - S) / 3, W + j * (E - W) / 3,              # coin sud-ouest
            S + (i + 1) * (N - S) / 3, W + (j + 1) * (E - W) / 3,  # coin nord-est
        ))


# ---------------------------------------------------------------------------
# 1. TÉLÉCHARGEMENT DES DONNÉES
# ---------------------------------------------------------------------------

def requete_zone(zone):
    """Construit la requête Overpass (langage Overpass QL) pour UNE zone."""
    s, w, n, e = zone
    bbox = f"{s},{w},{n},{e}"   # "bbox" = rectangle de recherche
    return f"""
[out:json][timeout:90];
(
  node["amenity"="restaurant"]({bbox});
  way["amenity"="restaurant"]({bbox});
);
out center tags;
"""
    # Explication de la requête Overpass :
    #   [out:json]            -> on veut la réponse au format JSON
    #   [timeout:90]          -> le serveur abandonne après 90 secondes
    #   node[...]             -> les restaurants qui sont des POINTS
    #   way[...]              -> les restaurants qui sont des BÂTIMENTS
    #   ["amenity"="restaurant"] -> filtre : seulement les restaurants
    #   (bbox)                -> seulement dans le rectangle de la zone
    #   out center tags       -> renvoyer le centre du bâtiment + les étiquettes
    #                            (nom, cuisine, adresse...)


def telecharger_zone(zone, tentatives=6):
    """Télécharge une zone, avec plusieurs essais si le serveur est saturé."""
    q = requete_zone(zone)
    for essai in range(tentatives):
        url = MIROIRS[essai % len(MIROIRS)]   # change de serveur à chaque essai
        try:
            r = requests.post(url, data={"data": q}, headers=HEADERS, timeout=120)
            r.raise_for_status()               # lève une erreur si 502, 406...
            return r.json()["elements"]        # la liste des restaurants trouvés
        except Exception as ex:
            print(f"  essai {essai + 1} échoué ({url}) : {ex}")
            time.sleep(5 * (essai + 1))        # pause de plus en plus longue
    raise RuntimeError("Impossible de télécharger cette zone, réessayez dans quelques minutes.")


def _centre(geom):
    """Renvoie (lon, lat) d'une géométrie GeoJSON (point, ligne ou polygone)."""
    coords = geom["coordinates"]
    t = geom["type"]
    if t == "Point":
        return coords[0], coords[1]       # un point a déjà ses coordonnées
    if t == "MultiPolygon":
        coords = coords[0][0]             # on prend le contour du 1er polygone
    elif t == "Polygon":
        coords = coords[0]                # contour extérieur du polygone
    elif t == "MultiLineString":
        coords = coords[0]
    # Pour un bâtiment, on calcule un point central en faisant la moyenne
    # des coordonnées de son contour
    lon = sum(c[0] for c in coords) / len(coords)
    lat = sum(c[1] for c in coords) / len(coords)
    return lon, lat


def lire_fichier(chemin):
    """Lit un export Overpass : JSON brut OSM (elements) ou GeoJSON (features)."""
    with open(chemin, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):        # déjà une liste d'éléments
        return data
    if "elements" in data:            # format JSON brut d'Overpass
        return data["elements"]
    if "features" in data:            # format GeoJSON (export d'Overpass Turbo)
        # On convertit le GeoJSON vers le même format que le JSON brut,
        # pour que la suite du script n'ait qu'un seul format à gérer
        elements = []
        for feat in data["features"]:
            props = feat.get("properties", {})
            ident = str(props.get("@id") or feat.get("id") or "")   # ex : "node/123"
            if "/" not in ident or not feat.get("geometry"):
                continue                                           # on saute si incomplet
            typ, num = ident.split("/", 1)                         # "node" et "123"
            lon, lat = _centre(feat["geometry"])
            tags = {k: v for k, v in props.items() if not k.startswith("@")}
            elements.append({"type": typ, "id": int(num), "lat": lat, "lon": lon, "tags": tags})
        return elements
    raise ValueError("Format de fichier non reconnu (ni 'elements' ni 'features').")


def telecharger():
    """Renvoie la liste des restaurants : depuis le fichier local, sinon depuis Overpass."""
    # Cas 1 : le fichier restos_paris.json existe -> aucun appel réseau
    if os.path.exists(CACHE):
        print(f"Lecture du fichier local {CACHE} (supprimez-le pour retélécharger)")
        return lire_fichier(CACHE)

    # Cas 2 : on télécharge les 9 zones une par une
    print("Téléchargement depuis Overpass, zone par zone...")
    uniques = {}   # dictionnaire : une même clé ne peut exister qu'une fois
    for i, zone in enumerate(ZONES, 1):
        fichier = f"zone_{i}.json"          # sauvegarde de chaque zone
        if os.path.exists(fichier):         # zone déjà téléchargée : on la relit
            print(f"Zone {i}/{len(ZONES)} déjà téléchargée")
            with open(fichier, encoding="utf-8") as f:
                elements_zone = json.load(f)
        else:                               # sinon, on la télécharge et on la sauvegarde
            print(f"Zone {i}/{len(ZONES)}...")
            elements_zone = telecharger_zone(zone)
            with open(fichier, "w", encoding="utf-8") as f:
                json.dump(elements_zone, f)
            time.sleep(3)                   # petite pause pour ménager le serveur
        for e in elements_zone:
            uniques[(e["type"], e["id"])] = e  # évite les doublons entre zones

    # On sauvegarde le résultat complet pour ne plus avoir à retélécharger
    elements = list(uniques.values())
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(elements, f)
    print(f"{len(elements)} éléments téléchargés et sauvegardés dans {CACHE}")
    return elements


# ---------------------------------------------------------------------------
# 2. NETTOYAGE DES DONNÉES
# ---------------------------------------------------------------------------

def transformer(elements):
    """Transforme chaque élément OSM en une ligne prête à insérer dans la table."""
    lignes = []
    for e in elements:
        tags = e.get("tags", {})        # les étiquettes : nom, cuisine, adresse...
        nom = tags.get("name")
        if not nom:
            continue  # on ignore les restaurants sans nom (inutilisables en recherche)

        # Position : un "node" a lat/lon directement ;
        # un "way" (bâtiment) a un point central dans "center"
        lat = e.get("lat") or e.get("center", {}).get("lat")
        lon = e.get("lon") or e.get("center", {}).get("lon")
        if lat is None or lon is None:
            continue                    # sans position, on ne peut pas le placer sur la carte

        # Un node et un way peuvent avoir le même numéro dans OSM :
        # on décale les "way" pour que chaque identifiant reste unique
        id_unique = e["id"] if e["type"] == "node" else e["id"] + 10_000_000_000_000

        # Adresse = numéro + rue (si l'un manque, on garde l'autre ; sinon None)
        adresse = " ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street")])) or None

        # Une ligne = un restaurant (l'ordre correspond à la requête INSERT plus bas)
        lignes.append((
            id_unique, nom, tags.get("cuisine"), adresse, tags.get("addr:postcode"),
            tags.get("phone"), tags.get("website"), tags.get("opening_hours"),
            lon, lat,   # longitude AVANT latitude : c'est l'ordre attendu par PostGIS
        ))
    return lignes


# ---------------------------------------------------------------------------
# 3. INSERTION DANS POSTGRESQL
# ---------------------------------------------------------------------------

def inserer(lignes):
    """Insère toutes les lignes dans la table "restaurants"."""
    conn = psycopg2.connect(**DB)             # connexion à PostgreSQL
    with conn, conn.cursor() as cur:          # "with conn" valide (commit) à la fin
        execute_values(
            cur,
            """
            INSERT INTO restaurants
              (id, nom, cuisine, adresse, code_postal, telephone, site_web, horaires, geom)
            VALUES %s
            ON CONFLICT (id) DO UPDATE SET
              nom = EXCLUDED.nom, cuisine = EXCLUDED.cuisine, adresse = EXCLUDED.adresse,
              code_postal = EXCLUDED.code_postal, geom = EXCLUDED.geom
            """,
            # Explication de la requête SQL :
            #   INSERT INTO restaurants (...) -> ajoute des lignes dans la table
            #   VALUES %s                     -> psycopg2 remplace %s par toutes les lignes d'un coup
            #   ON CONFLICT (id) DO UPDATE    -> si l'id existe déjà, on MET À JOUR la ligne
            #                                    au lieu de la dupliquer (on peut relancer le script)
            #   EXCLUDED.xxx                  -> la nouvelle valeur qu'on essayait d'insérer
            lignes,
            # Ce modèle décrit comment chaque ligne est écrite. Pour la colonne "geom" :
            #   ST_MakePoint(lon, lat)  -> crée un point GPS
            #   ST_SetSRID(..., 4326)   -> précise le système de coordonnées GPS (WGS 84)
            #   ::geography             -> convertit en type "geography" (distances en mètres)
            template="(%s,%s,%s,%s,%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography)",
        )
    conn.close()   # on ferme la connexion


# ---------------------------------------------------------------------------
# PROGRAMME PRINCIPAL : s'exécute quand on lance "python import_data.py"
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    elements = telecharger()      # 1. récupérer les données
    lignes = transformer(elements)  # 2. les nettoyer
    inserer(lignes)               # 3. les écrire dans PostgreSQL
    print(f"{len(lignes)} restaurants importés.")
"""Petite API Flask : renvoie les restaurants en GeoJSON pour la carte."""
import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, jsonify, request
from flask_cors import CORS

DB = dict(host="localhost", port=5432, user="resto", password="resto", dbname="restos")
app = Flask(__name__)
CORS(app)


def requete(sql, params=()):
    conn = psycopg2.connect(**DB)
    with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    conn.close()
    return rows


@app.get("/api/restaurants")
def restaurants():
    lat = request.args.get("lat", type=float, default=48.8530)
    lon = request.args.get("lon", type=float, default=2.3499)
    rayon = request.args.get("rayon", type=int, default=500)
    cuisine = request.args.get("cuisine") or None
    q = request.args.get("q") or None

    sql = """
        SELECT id, nom, cuisine, adresse, code_postal,
               ST_Y(geom::geometry) AS lat, ST_X(geom::geometry) AS lon,
               round(ST_Distance(geom, ST_MakePoint(%(lon)s, %(lat)s)::geography)) AS distance_m
        FROM restaurants
        WHERE ST_DWithin(geom, ST_MakePoint(%(lon)s, %(lat)s)::geography, %(rayon)s)
          AND (%(cuisine)s::text IS NULL OR cuisine ILIKE '%%' || %(cuisine)s || '%%')
          AND (%(q)s::text IS NULL OR recherche @@ websearch_to_tsquery('french', %(q)s))
        ORDER BY distance_m
        LIMIT 300
    """
    rows = requete(sql, dict(lat=lat, lon=lon, rayon=rayon, cuisine=cuisine, q=q))
    features = [{
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
        "properties": {k: r[k] for k in ("id", "nom", "cuisine", "adresse", "code_postal", "distance_m")},
    } for r in rows]
    return jsonify({"type": "FeatureCollection", "features": features})


@app.get("/api/cuisines")
def cuisines():
    rows = requete("""SELECT split_part(cuisine, ';', 1) AS cuisine, count(*) AS nb
                      FROM restaurants WHERE cuisine IS NOT NULL
                      GROUP BY 1 ORDER BY nb DESC LIMIT 25""")
    return jsonify(rows)


if __name__ == "__main__":
    app.run(port=5000, debug=True)
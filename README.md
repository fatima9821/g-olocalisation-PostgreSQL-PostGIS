Restos de Paris — PostgreSQL + PostGIS
Lancer le projet
bash
docker compose up -d                 # démarre PostgreSQL + PostGIS
pip install -r requirements.txt
python import_data.py                # importe les restaurants de Paris (OSM)
python app.py                        # API sur http://localhost:5000

Puis ouvrir index.html dans le navigateur (extension « Live Server » de VS Code recommandée).

Requêtes SQL de démo
bash
docker exec -i restos_db psql -U resto -d restos < q
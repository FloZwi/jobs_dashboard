# Job-Dashboard (Weg 2)
1. Neues GitHub-Repository anlegen, alle Dateien hochladen (Ordner .github und data inklusive).
2. Settings > Pages > Source: Branch main, Ordner / (root). Die Seite liegt dann unter https://<name>.github.io/<repo>/
3. Actions > "Taegliche Jobsuche" > Run workflow (erster Lauf), danach läuft es täglich um 5 Uhr UTC.
4. Wunschkriterien ändern: config.json (Regionen, Rollen, Gehaltsziel, Beobachtungstage bis "belegt").
Hinweis: Pages ist bei kostenlosen Konten öffentlich, damit auch jobs.json. Lokal: python fetch_jobs.py, dann python -m http.server und index.html öffnen.

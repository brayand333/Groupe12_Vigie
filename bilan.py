"""Affiche l'état de la base : python bilan.py"""
import sqlite3

db = sqlite3.connect("data/vigie.sqlite")
tables = [t for (t,) in db.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
for t in tables:
    print(f"{t:12s}", db.execute(f"select count(*) from {t}").fetchone()[0])

if "captures" in tables:
    print("\nCaptures :")
    for ligne in db.execute("select annonce, navigateur, substr(sha256, 1, 12), date from captures order by annonce"):
        print("  ", ligne)

print("\nPhotos par annonce (plus de 3 = galerie chargée par JavaScript) :")
for ligne in db.execute("select annonce, count(*) from photos group by annonce having count(*) > 3 order by annonce"):
    print("  ", ligne)
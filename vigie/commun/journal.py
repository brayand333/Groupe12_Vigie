
"""Journal SQLite des requêtes HTTP réellement envoyées."""
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


SCHEMA = """CREATE TABLE IF NOT EXISTS requetes(
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    statut INTEGER NOT NULL,
    octets INTEGER NOT NULL,
    duree_ms INTEGER NOT NULL,
    date TEXT NOT NULL
)"""


class Journal:
    def __init__(self, chemin=":memory:"):
        if chemin != ":memory:":
            Path(chemin).parent.mkdir(parents=True, exist_ok=True)

        self._c = sqlite3.connect(chemin, check_same_thread=False)
        self._verrou = threading.Lock()
        self._c.execute(SCHEMA)
        self._c.commit()

    def enregistrer(self, source, url, statut, octets, duree_ms):
        """Enregistre une requête. Statut 0 = erreur réseau ou absence de réponse."""
        with self._verrou:
            self._c.execute(
                "INSERT INTO requetes VALUES (?, ?, ?, ?, ?, ?)",
                (
                    source,
                    url,
                    statut,
                    octets,
                    duree_ms,
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )
            self._c.commit()

    def compter(self, source=None, statut=None):
        requete = "SELECT COUNT(*) FROM requetes WHERE 1=1"
        parametres = []

        if source:
            requete += " AND source=?"
            parametres.append(source)

        if statut is not None:
            requete += " AND statut=?"
            parametres.append(statut)

        with self._verrou:
            return self._c.execute(requete, parametres).fetchone()[0]

    def lignes(self):
        with self._verrou:
            return self._c.execute(
                "SELECT * FROM requetes ORDER BY rowid"
            ).fetchall()

    @property
    def connexion(self):
        return self._c

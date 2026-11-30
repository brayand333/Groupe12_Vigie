"""Mission 1 : tests du module commun, sans réseau (MockTransport) et sans attente réelle (horloge simulée)."""
import asyncio, pytest, httpx2
from vigie.commun import (ClientAsync, ClientSync, Journal, RegleSource, Interdit, TropDeRequetes, ErreurRobots,
                          charger, ConfigInvalide, delai_apres_refus)
from vigie.commun.politesse import Politesse

ROBOTS = "User-agent: *\nDisallow: /recherche\nDisallow: /images/originaux/\nCrawl-delay: 1\n"


class Temps:
    """Horloge simulée : dormir() fait avancer le temps sans attendre."""
    def __init__(self): self.t = 1000.0; self.pauses = []
    def horloge(self): return self.t
    async def dormir(self, s): self.pauses.append(s); self.t += s
    def dormir_sync(self, s): self.pauses.append(s); self.t += s


def regle(**kw):
    base = dict(nom="wouri", base_url="http://site", user_agent="VigieWouri/1.0 (+G12; a@b.cm)", delai_min=1.2,
                max_simultanees=2, respecter_robots=True)
    base.update(kw)
    return RegleSource(**base)


def site(temps, reponses=None, robots=ROBOTS):
    """Transport simulé. Renvoie (transport, journal des appels [(chemin, instant)])."""
    appels, reponses = [], dict(reponses or {})

    def h(req):
        appels.append((req.url.path + (("?" + req.url.query.decode()) if req.url.query else ""), temps.t))
        if req.url.path == "/robots.txt":
            return httpx2.Response(200, text=robots)
        rep = reponses.get(req.url.path)
        if isinstance(rep, list):
            rep = rep.pop(0) if len(rep) > 1 else rep[0]
        return rep or httpx2.Response(200, text="ok")
    return httpx2.MockTransport(h), appels


def client(temps, transport, **kw):
    return ClientAsync(kw.pop("regle", regle()), Journal(), transport=transport, dormir=temps.dormir,
                       horloge=temps.horloge, **kw)


def run(coro): return asyncio.run(coro)


# ---- robots.txt -------------------------------------------------------------
def test_adresse_interdite_jamais_demandee():
    tps = Temps(); tr, appels = site(tps)
    async def go():
        async with client(tps, tr) as c:
            for url in ("/recherche?q=a", "/images/originaux/x.jpg"):
                with pytest.raises(Interdit):
                    await c.get(url)
            r = await c.get("/annonces/")
            assert r.status_code == 200
    run(go())
    chemins = [p for p, _ in appels]
    assert chemins == ["/robots.txt", "/annonces/"]          # rien d'interdit n'a été envoyé
    assert not any(p.startswith(("/recherche", "/images/originaux")) for p in chemins)


def test_robots_lu_avant_la_premiere_requete():
    tps = Temps(); tr, appels = site(tps)
    run((lambda: _un(tps, tr))())
    assert appels[0][0] == "/robots.txt"


async def _un(tps, tr):
    async with client(tps, tr) as c:
        await c.get("/annonces/")


@pytest.mark.parametrize("statut,attendu", [(404, True), (403, False)])
def test_robots_absent_ou_interdit(statut, attendu):
    p = Politesse(regle())
    p.charger_robots(statut, "")
    assert p.autorise("http://site/recherche") is attendu


def test_robots_en_erreur_serveur_suspend_la_collecte():
    with pytest.raises(ErreurRobots):
        Politesse(regle()).charger_robots(503, "")


# ---- rythme et Crawl-delay --------------------------------------------------
def test_crawl_delay_et_delai_minimum_appliques():
    tps = Temps(); tr, appels = site(tps)
    async def go():
        async with client(tps, tr, regle=regle(delai_min=0.5)) as c:   # Crawl-delay (1 s) > délai configuré
            for i in range(3):
                await c.get(f"/annonces/?page={i}")
    run(go())
    instants = [t for _, t in appels]
    assert all(b - a >= 1.0 - 1e-9 for a, b in zip(instants, instants[1:]))


def test_delai_configure_superieur_au_crawl_delay():
    tps = Temps(); tr, appels = site(tps)
    async def go():
        async with client(tps, tr) as c:
            await c.get("/a"); await c.get("/b")
    run(go())
    assert appels[-1][1] - appels[-2][1] >= 1.2 - 1e-9


# ---- 429 / 503 / Retry-After ------------------------------------------------
def test_429_avec_retry_after_retarde_la_requete_suivante():
    tps = Temps()
    tr, appels = site(tps, {"/x": [httpx2.Response(429, headers={"Retry-After": "7"}), httpx2.Response(200)]})
    async def go():
        async with client(tps, tr) as c:
            r = await c.get("/x")
            assert r.status_code == 200
    run(go())
    x = [t for p, t in appels if p == "/x"]
    assert len(x) == 2 and x[1] - x[0] >= 7.0


@pytest.mark.parametrize("statut", [429, 503])
def test_sans_retry_after_attente_d_au_moins_5_secondes(statut):
    tps = Temps()
    tr, appels = site(tps, {"/x": [httpx2.Response(statut), httpx2.Response(200)]})
    async def go():
        async with client(tps, tr) as c:
            await c.get("/x")
    run(go())
    x = [t for p, t in appels if p == "/x"]
    assert x[1] - x[0] >= 5.0


def test_attente_croissante_sans_retry_after():
    assert [delai_apres_refus(None, i) for i in range(4)] == [5.0, 10.0, 20.0, 40.0]


def test_retry_after_en_date_http():
    from datetime import datetime, timezone
    now = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)
    assert delai_apres_refus("Mon, 30 Nov 2026 12:00:09 GMT", 0, maintenant=now) == 9.0
    assert delai_apres_refus("n'importe quoi", 1) == 10.0


def test_la_pause_vaut_pour_toutes_les_requetes_de_la_source():
    """Un 429 retarde aussi les requêtes des autres tâches, pas seulement celle qui l'a reçu."""
    tps = Temps()
    tr, appels = site(tps, {"/x": [httpx2.Response(429, headers={"Retry-After": "9"}), httpx2.Response(200)]})
    async def go():
        async with client(tps, tr) as c:
            await asyncio.gather(c.get("/x"), c.get("/y"))
    run(go())
    t429 = min(t for p, t in appels if p == "/x")
    assert all(t - t429 >= 9.0 for p, t in appels if p == "/y" and t > t429)


def test_abandon_apres_plusieurs_refus():
    tps = Temps(); tr, _ = site(tps, {"/x": httpx2.Response(429)})
    async def go():
        async with client(tps, tr, essais=3) as c:
            with pytest.raises(TropDeRequetes):
                await c.get("/x")
    run(go())


# ---- concurrence ------------------------------------------------------------
def test_au_plus_trois_requetes_simultanees_pour_commons():
    etat = {"en_cours": 0, "max": 0}
    async def h(req):
        etat["en_cours"] += 1; etat["max"] = max(etat["max"], etat["en_cours"])
        await asyncio.sleep(0.02)
        etat["en_cours"] -= 1
        return httpx2.Response(200, text="{}")
    r = RegleSource("commons", "http://commons", "VigieWouri/1.0 (a@b.cm)", delai_min=0.0, max_simultanees=3,
                    respecter_robots=False)
    async def go():
        async with ClientAsync(r, Journal(), transport=httpx2.MockTransport(h)) as c:
            await asyncio.gather(*(c.get(f"/w/api.php?n={i}") for i in range(12)))
    run(go())
    assert etat["max"] <= 3 and etat["max"] >= 2


# ---- journal et en-têtes ----------------------------------------------------
def test_chaque_requete_est_journalisee_avec_ua_correct():
    tps = Temps(); vus = []
    async def h(req):
        vus.append(req.headers["user-agent"])
        return httpx2.Response(200, text="robots" if req.url.path == "/robots.txt" else "abcde")
    j = Journal()
    async def go():
        async with ClientAsync(regle(), j, transport=httpx2.MockTransport(h), dormir=tps.dormir,
                               horloge=tps.horloge) as c:
            await c.get("/annonces/")
    run(go())
    lignes = j.lignes()
    assert [l[1] for l in lignes] == ["http://site/robots.txt", "http://site/annonces/"]
    assert lignes[1][0] == "wouri" and lignes[1][2] == 200 and lignes[1][3] == 5
    assert all(u == "VigieWouri/1.0 (+G12; a@b.cm)" for u in vus)


def test_erreur_reseau_journalisee_statut_0_puis_reprise():
    tps = Temps(); n = {"i": 0}
    async def h(req):
        if req.url.path == "/robots.txt": return httpx2.Response(200, text=ROBOTS)
        n["i"] += 1
        if n["i"] == 1: raise httpx2.ConnectError("coupure")
        return httpx2.Response(200)
    j = Journal()
    async def go():
        async with ClientAsync(regle(), j, transport=httpx2.MockTransport(h), dormir=tps.dormir,
                               horloge=tps.horloge) as c:
            assert (await c.get("/x")).status_code == 200
    run(go())
    assert j.compter(statut=0) == 1 and j.compter(statut=200) == 2


def test_client_synchrone_meme_politique():
    tps = Temps(); tr, appels = site(tps, {"/x": [httpx2.Response(429, headers={"Retry-After": "6"}),
                                                    httpx2.Response(200)]})
    c = ClientSync(regle(), Journal(), transport=tr, dormir=tps.dormir_sync, horloge=tps.horloge)
    with pytest.raises(Interdit):
        c.get("/recherche?q=a")
    assert c.get("/x").status_code == 200
    x = [t for p, t in appels if p == "/x"]
    assert x[1] - x[0] >= 6.0 and not any(p.startswith("/recherche") for p, _ in appels)


# ---- configuration ----------------------------------------------------------
def test_config_refuse_les_valeurs_d_exemple(tmp_path):
    f = tmp_path / ".env"
    f.write_text("VIGIE_GROUPE=G12\nVIGIE_COURRIEL=prenom.nom@exemple.cm\n")
    with pytest.raises(ConfigInvalide):
        charger(str(f))
    f.write_text("VIGIE_GROUPE=G12\n")
    with pytest.raises(ConfigInvalide):
        charger(str(f))


def test_config_valide_et_user_agents(tmp_path):
    f = tmp_path / ".env"
    f.write_text("VIGIE_GROUPE=G12\nVIGIE_COURRIEL=equipe.g12@gmail.com\n")
    cfg = charger(str(f))
    assert cfg.ua_wouri == "VigieWouri/1.0 (+G12; equipe.g12@gmail.com)"
    assert "equipe.g12@gmail.com" in cfg.ua_commons("httpx2/2.16")

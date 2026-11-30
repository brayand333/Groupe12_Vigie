"""Ajouts à la Mission 1 faits pour la Mission 2 : ClientSync partageable avec Scrapy ; .env écrit par le Bloc-notes."""
import httpx2

from vigie.commun import ClientSync, Journal, Politesse, RegleSource, charger

ROBOTS = "User-agent: *\nDisallow: /recherche\nCrawl-delay: 1\n"
REGLE = RegleSource("wouri", "http://site", "VigieWouri/1.0 (+G12; a@b.cm)", delai_min=1.2, max_simultanees=2)


def test_assurer_robots_une_seule_fois_et_politesse_partagee():
    appels = []

    def h(req):
        appels.append(req.url.path)
        return httpx2.Response(200, text=ROBOTS)

    pol = Politesse(REGLE, horloge=lambda: 0.0)
    journal = Journal()
    c = ClientSync(REGLE, journal, transport=httpx2.MockTransport(h), dormir=lambda s: None, politesse=pol)
    c.assurer_robots()
    c.assurer_robots()
    assert appels == ["/robots.txt"] and c.politesse is pol
    assert pol.robots_charge and not pol.autorise("http://site/recherche?q=a")      # l'état est visible du middleware
    assert journal.compter() == 1


def test_env_avec_bom_windows(tmp_path):
    f = tmp_path / ".env"
    f.write_bytes("\ufeffVIGIE_GROUPE=G12\r\nVIGIE_COURRIEL=moi@gmail.com\r\n".encode("utf-8"))
    cfg = charger(str(f))
    assert cfg.groupe == "G12" and cfg.courriel == "moi@gmail.com"


def test_client_async_attend_le_retry_after_meme_pour_une_requete_deja_reservee():
    import asyncio
    from vigie.commun import ClientAsync
    t = [1000.0]
    envois = []
    etat = {"n": 0}

    def h(req):
        if req.url.path == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\n")
        envois.append((req.url.path, t[0]))
        if req.url.path == "/a" and etat["n"] == 0:
            etat["n"] = 1
            return httpx2.Response(429, headers={"Retry-After": "9"})
        return httpx2.Response(200, text="ok")

    async def dormir(s):
        await asyncio.sleep(0)
        t[0] += s

    async def go():
        c = ClientAsync(REGLE, Journal(), transport=httpx2.MockTransport(h), dormir=dormir, horloge=lambda: t[0])
        async with c:
            await asyncio.gather(c.get("/a"), c.get("/b"))
    asyncio.run(go())
    premiers = {chemin: instant for chemin, instant in envois}
    debut = envois[0][1]
    assert all(instant - debut >= 9 - 1e-9 for chemin, instant in envois[1:])   # rien ne part avant la fin du Retry-After

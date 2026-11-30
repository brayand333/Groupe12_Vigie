from vigie.collecte import ClientPoli, InterditParRobots, init_db, BASE_URL, USER_AGENT

init_db()
c = ClientPoli("wouri", BASE_URL, USER_AGENT)
for chemin in ("/", "/recherche?q=test", "/images/originaux/x.jpg"):
    try:
        print(chemin, c.get(BASE_URL + chemin).status_code)
    except InterditParRobots:
        print(chemin, "INTERDIT PAR ROBOTS.TXT")
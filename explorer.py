import re
import sys

from vigie.collecte import ClientPoli, init_db, BASE_URL, USER_AGENT

init_db()
c = ClientPoli("wouri", BASE_URL, USER_AGENT)
chemin = sys.argv[1] if len(sys.argv) > 1 else "/"
html = c.get(BASE_URL + chemin).text

print("Taille du HTML :", len(html))
print("LIENS :")
for lien in sorted(set(re.findall(r'href="([^"]+)"', html))):
    print("  ", lien)
print("JSON-LD :")
for bloc in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S):
    print(bloc.strip())
print("IMAGES :")
for img in re.findall(r'<img[^>]*>', html):
    print("  ", img)
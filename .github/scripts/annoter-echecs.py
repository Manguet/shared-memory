"""Publie les tests en échec en annotations GitHub (lisibles sans connexion via l'API publique)."""
import re
import sys

texte = open(sys.argv[1], encoding="utf-8", errors="replace").read()
blocs = re.split(r"^={50,}$", texte, flags=re.M)
echecs = []
for bloc in blocs[1:]:
    lignes = bloc.strip().splitlines()
    if not lignes or not re.match(r"^(FAIL|ERROR):", lignes[0]):
        continue
    corps = [l for l in lignes[1:] if not re.match(r"^-{50,}$", l)]
    echecs.append((lignes[0], "\n".join(corps[-12:])))
for titre, detail in echecs[:9]:
    message = (titre + "\n" + detail).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print("::error title=%s::%s" % (titre[:120].replace(":", " "), message[:3500]))
if len(echecs) > 9:
    print("::error title=autres échecs::%d tests en échec au total" % len(echecs))

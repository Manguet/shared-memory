"""Publie les tests en échec en annotations GitHub (lisibles sans connexion via l'API publique)."""
import sys
import xml.etree.ElementTree as ET

echecs = []
for cas in ET.parse(sys.argv[1]).getroot().iter("testcase"):
    for genre in ("failure", "error"):
        el = cas.find(genre)
        if el is not None:
            titre = "%s.%s" % (cas.get("classname", ""), cas.get("name", ""))
            detail = "\n".join((el.text or el.get("message") or "").strip().splitlines()[-12:])
            echecs.append((titre, detail))
for titre, detail in echecs[:9]:
    message = (titre + "\n" + detail).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print("::error title=%s::%s" % (titre[:120].replace(":", " "), message[:3500]))
if len(echecs) > 9:
    print("::error title=autres echecs::%d tests en echec au total" % len(echecs))

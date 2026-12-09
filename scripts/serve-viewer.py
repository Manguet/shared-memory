#!/usr/bin/env python3
"""Serveur local de la vue mémoire (127.0.0.1). N'écrit que dans la copie de travail du vault et sous
~/.shared-memory, ne commit ni ne pousse.

Usage: serve-viewer.py --projet <dossier> <assets-dir> [port]
       serve-viewer.py <vault-dir> <template-html> [port]   (ancienne forme, un seul vault)
- GET /            -> HTML du viewer, DATA = vaults (nom, url) et jeton d'écriture
- GET /fact?f=…    -> body d'UN fait (chemin validé : reste dans le vault, .md)
- GET /search?q=…  -> grep full-text sur les faits, renvoie les métadonnées matchantes
- GET /assets/<nom>        -> fichiers .css .js .svg de assets_dir (à plat)
- GET /api/faits|resume|activite|propositions|brouillons|a-reverifier|qualite|comparer
- POST /api/action/<nom>   -> garder-mienne, garder-equipe, garder-suppression, revu, corriger-lint
Chaque route accepte v=<index du vault> (défaut 0). Bind 127.0.0.1 uniquement.
"""
import datetime
import importlib.util
import json
import os
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs, unquote

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bv = _load("build_viewer", "build-viewer.py")
reshard = _load("reshard", "reshard.py")
embed = _load("embed", "embed.py")
journal = _load("journal", "journal.py")
stale = _load("stale", "stale.py")
vue_vaults = _load("vue_vaults", "vue_vaults.py")
vue_etat = _load("vue_etat", "vue_etat.py")
vue_actions = _load("vue_actions", "vue_actions.py")

MIME = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".svg": "image/svg+xml"}
ACTIONS = ("garder-mienne", "garder-equipe", "garder-suppression", "revu", "corriger-lint")

SLUG_RE = re.compile(r"^[a-z0-9-]+$")
# Domaine : un slug, ou un chemin de sous-domaines (mailing/transactionnel). Chaque segment = slug.
DOMAIN_RE = re.compile(r"^[a-z0-9-]+(/[a-z0-9-]+)*$")
_PART_SEG_RE = re.compile(r"^part-\d+$")
TYPES = {"project", "reference", "user", "feedback"}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _fact_text(name, description, type_, body, reviewed=None, local=False):
    """reviewed None : aujourd'hui. Chaîne vide : aucune date (fait jamais revu)."""
    if reviewed is None:
        reviewed = datetime.date.today().isoformat()
    rev = "  reviewed: %s\n" % reviewed if reviewed else ""
    loc = "  local: true\n" if local else ""
    return ("---\nname: %s\ndescription: %s\nmetadata:\n  type: %s\n%s%s---\n%s\n"
            % (name, description, type_, rev, loc, body))


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _reviewed_origine(full):
    """Date `reviewed` du fait sur disque si elle est une date AAAA-MM-JJ valide, sinon ""."""
    try:
        fm, _ = bv.parse_md(full)
    except OSError:
        return ""
    val = (fm.get("metadata.reviewed") or fm.get("reviewed") or "").strip()
    if not _DATE_RE.match(val):
        return ""
    try:
        datetime.date.fromisoformat(val)
    except ValueError:
        return ""
    return val


def _validate(data):
    name = (data.get("name") or "").strip()
    typ = (data.get("type") or "").strip()
    if not SLUG_RE.match(name):
        raise ApiError(400, "nom invalide (slug attendu : a-z 0-9 -)")
    if typ not in TYPES:
        raise ApiError(400, "type invalide")
    domain = (data.get("domain") or "").strip()
    if typ == "user":                      # seul `user` est perso par nature (feedback : choix au promote)
        domain = ""
    elif domain:
        if not DOMAIN_RE.match(domain):
            raise ApiError(400, "domaine invalide (slug, ou sous-domaines a-z0-9- séparés par /)")
        if any(_PART_SEG_RE.match(seg) for seg in domain.split("/")):
            raise ApiError(400, "« part-NN » est réservé au découpage automatique (reshard)")
    desc = (data.get("description") or "").replace("\r", " ").replace("\n", " ").strip()
    # Drapeau « local » : fait privé au poste, ignoré par l'index (coercition souple).
    local = data.get("local") is True or str(data.get("local") or "").strip().lower() == "true"
    return name, typ, domain, local, desc, data.get("body", "") or ""


def _rel_for(name, domain):
    return (domain + "/" + name + ".md") if domain else (name + ".md")


def _dans_vault(vault, rel, message):
    """Chemin absolu de `rel` dans le vault, ou ApiError 404.

    Seul contrôle de chemin du serveur : résolu par realpath (liens symboliques compris), il doit
    rester sous le vault, et jamais sous son dossier .git. Le garde startswith porte directement
    sur le chemin renvoyé (forme reconnue par les analyseurs comme CodeQL)."""
    base = os.path.realpath(vault)
    try:
        full = os.path.realpath(os.path.join(base, rel or ""))
    except (ValueError, OSError):
        raise ApiError(404, message)
    if not rel or not full.startswith(base + os.sep):
        raise ApiError(404, message)
    if full == os.path.join(base, ".git") or full.startswith(os.path.join(base, ".git") + os.sep):
        raise ApiError(404, message)
    return full


def _safe_path(vault, rel):
    full = _dans_vault(vault, rel, "chemin hors vault")
    if not full.endswith(".md"):
        raise ApiError(404, "chemin hors vault")
    return full


def _metadata(vault):
    facts, index_body = bv.collect_facts(vault, include_body=False)
    return {"facts": facts, "index": index_body, "vault": os.path.basename(os.path.abspath(vault)),
            "count": len(facts)}


def _journal(vault, type_, message):
    """Journal best effort : un journal illisible ne fait pas échouer l'action réussie."""
    try:
        journal.append(vault, type_, message)
    except OSError:
        pass


def _oserror_message(e):
    """Message d'une OSError sans nom de fichier (pas de chemin dans les réponses)."""
    return "erreur: %s" % (e.strerror or "erreur d'accès au disque")


def create_fact(vault, data):
    name, typ, domain, local, desc, body = _validate(data)
    full = _safe_path(vault, _rel_for(name, domain))
    if os.path.exists(full):
        raise ApiError(400, "un fait « %s » existe déjà ici" % name)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8", newline="\n") as f:
        f.write(_fact_text(name, desc, typ, body, local=local))
    reshard.reshard(vault)
    _journal(vault, "FAIT", "fait créé : %s" % _rel_for(name, domain))
    return _metadata(vault)


def update_fact(vault, file, data):
    old = _safe_path(vault, file)
    if not os.path.isfile(old):
        raise ApiError(404, "fait introuvable")
    name, typ, domain, local, desc, body = _validate(data)
    new = _safe_path(vault, _rel_for(name, domain))
    if new != old and os.path.exists(new):
        raise ApiError(400, "un fait « %s » existe déjà à cet emplacement" % name)
    # La date de revue n'avance que sur vérification explicite (case « J'ai vérifié ce fait
    # contre le code ») : modifier ou déplacer un fait garde sa date d'origine.
    reviewed = None if data.get("verifie") is True else _reviewed_origine(old)
    os.makedirs(os.path.dirname(new), exist_ok=True)
    with open(new, "w", encoding="utf-8", newline="\n") as f:
        f.write(_fact_text(name, desc, typ, body, reviewed=reviewed, local=local))
    if new != old:
        os.remove(old)
    reshard.reshard(vault)
    _journal(vault, "FAIT", "fait modifié : %s" % _rel_for(name, domain))
    return _metadata(vault)


def delete_fact(vault, file):
    full = _safe_path(vault, file)
    if not os.path.isfile(full):
        raise ApiError(404, "fait introuvable")
    os.remove(full)
    reshard.reshard(vault)
    _journal(vault, "FAIT", "fait supprimé : %s" % file)
    return _metadata(vault)


def _safe_dir(vault, name):
    return _dans_vault(vault, name, "domaine hors vault")


def _patch_memory_domain(vault, old, new):
    path = os.path.join(vault, "MEMORY.md")
    if not os.path.isfile(path):
        return
    ptr_old, ptr_new = "index/%s.md" % old, "index/%s.md" % new
    out = []
    with open(path, encoding="utf-8", errors="surrogateescape") as _fh:
        _content = _fh.read()
    for line in _content.splitlines(keepends=True):
        if ptr_old in line:                      # ligne de domaine : patch pointeur + libellé en gras
            line = line.replace(ptr_old, ptr_new).replace("**%s**" % old, "**%s**" % new)
        out.append(line)
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
        f.write("".join(out))


def rename_domain(vault, old, new):
    if not SLUG_RE.match(old or "") or not SLUG_RE.match(new or ""):
        raise ApiError(400, "domaine invalide (slug attendu)")
    old_dir, new_dir = _safe_dir(vault, old), _safe_dir(vault, new)
    if not os.path.isdir(old_dir):
        raise ApiError(404, "domaine introuvable")
    if os.path.exists(new_dir):
        raise ApiError(400, "le domaine « %s » existe déjà" % new)
    os.rename(old_dir, new_dir)
    _patch_memory_domain(vault, old, new)
    reshard.reshard(vault)
    _journal(vault, "FAIT", "domaine renommé : %s vers %s" % (old, new))
    return _metadata(vault)


def similar(vault, data):
    text = "\n".join(((data.get("name") or "").strip(),
                      (data.get("description") or "").strip(),
                      data.get("body", "") or ""))
    facts, _ = bv.collect_facts(vault, include_body=True)
    embed_fn = embed.load_fastembed_embed_fn()
    store = {} if embed_fn is None else embed.refresh_store(facts, {}, embed_fn)
    return embed.find_similar(text, facts, store, embed_fn, exclude=(data.get("exclude") or None))


def _vaults_list(vaults):
    if isinstance(vaults, str):
        return [{"nom": os.path.basename(os.path.abspath(vaults)), "url": "",
                 "clone": vaults, "depots": []}]
    return list(vaults)


def _perimes(clone):
    today = datetime.date.today()
    facts, _ = bv.collect_facts(clone, include_body=False)
    return [f for f in facts if f["type"] != "user" and not f["local"]
            and stale.is_stale(f["reviewed"], today)]


def make_handler(vaults, template, assets_dir=None):
    vlist = _vaults_list(vaults)
    token = secrets.token_hex(16)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="text/plain; charset=utf-8"):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass                             # client parti avant la fin : rien à faire

        def _fail(self, code, message):
            """Erreur : JSON pour /api/*, texte brut pour les routes historiques."""
            if urlparse(self.path).path.startswith("/api/"):
                self._send(code, json.dumps({"erreur": message}, ensure_ascii=False),
                           "application/json; charset=utf-8")
            else:
                self._send(code, message)

        def _host_ok(self):
            """Anti DNS rebinding : n'accepte que les noms locaux sur NOTRE port. Un site tiers dont
            le domaine résout vers 127.0.0.1 envoie son propre nom dans Host -> 403, et ne peut ni
            lire le vault ni récupérer le jeton d'écriture servi par GET /."""
            port = self.server.server_address[1]
            host = (self.headers.get("Host") or "").strip().lower()
            if host in ("127.0.0.1:%d" % port, "localhost:%d" % port):
                return True
            self._send(403, "hôte non autorisé")
            return False

        def _vault(self, query):
            """Clone du vault choisi par v=<index> (défaut 0), sinon 404."""
            raw = (parse_qs(query, keep_blank_values=True).get("v") or ["0"])[0]
            if not raw.isascii() or not raw.isdigit() or int(raw) >= len(vlist):
                raise ApiError(404, "vault inconnu")
            return vlist[int(raw)]["clone"]

        def _static(self, name):
            ext = os.path.splitext(name)[1]
            if (assets_dir is None or ext not in MIME or not name or name.startswith(".")
                    or "/" in name or "\\" in name or "\0" in name):
                raise ApiError(404, "not found")
            try:
                # Le nom servi vient de la liste du dossier, jamais de la requête.
                trouve = next((n for n in os.listdir(assets_dir) if n == name), None)
                if trouve is None:
                    raise ApiError(404, "not found")
                full = os.path.join(assets_dir, trouve)
                if not os.path.isfile(full):
                    raise ApiError(404, "not found")
                with open(full, "rb") as f:
                    data = f.read()
            except OSError:
                raise ApiError(404, "not found")
            self._send(200, data, MIME[ext])

        def _comparer(self, vault, query):
            f = (parse_qs(query).get("f") or [""])[0]
            copies = [m for m in vue_etat.mises_de_cote(vault) if m["file"] == f]
            if not f or not copies or copies[0]["copie"] is None:
                raise ApiError(404, "aucune copie mise de côté pour ce fait")
            with open(copies[0]["copie"], encoding="utf-8", errors="replace") as fh:
                mienne = fh.read()
            return {"mienne": mienne, "equipe": vue_etat.version_equipe(vault, f)}

        def _api_get(self, name, vault, query):
            depots = next((v["depots"] for v in vlist if v["clone"] == vault), [])
            if name == "faits":
                return bv.collect_facts(vault, include_body=False)[0]
            if name == "resume":
                return vue_etat.resume(vault, depots)
            if name == "activite":
                return vue_etat.activite(vault)
            if name == "propositions":
                return vue_etat.propositions(vault)
            if name == "brouillons":
                return {"brouillons": vue_etat.brouillons(vault),
                        "mises_de_cote": [{k: v for k, v in m.items() if k != "copie"}
                                          for m in vue_etat.mises_de_cote(vault)]}
            if name == "comparer":
                return self._comparer(vault, query)
            if name == "qualite":
                constats = vue_etat.qualite(vault)
                if constats is None:
                    raise ApiError(500, "contrôle de qualité impossible")
                return constats
            if name == "a-reverifier":
                return {"perimes": _perimes(vault),
                        "code_disparu": vue_etat.code_disparu(vault, depots),
                        "seuil_jours": vue_etat.stale.STALE_DAYS}
            raise ApiError(404, "not found")

        def do_GET(self):
            if not self._host_ok():
                return
            u = urlparse(self.path)
            try:
                if u.path.startswith("/assets/"):
                    self._static(unquote(u.path[len("/assets/"):]))
                    return
                if u.path != "/":                    # la page elle-même ne dépend d'aucun vault
                    vault = self._vault(u.query)
                if u.path == "/":
                    # Le front ne lit que la liste des vaults et le jeton : les faits passent
                    # par /api/faits, jamais par la page.
                    data = {"vaults": [{"nom": v["nom"], "url": v["url"]} for v in vlist],
                            "token": token}
                    # « < » encodé en < (JSON valide) : un texte de fait ne peut pas
                    # refermer le <script> qui reçoit DATA.
                    injecte = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
                    with open(template, encoding="utf-8") as _tf:
                        html = _tf.read().replace("/*__DATA__*/", injecte)
                    self._send(200, html, "text/html; charset=utf-8")
                elif u.path == "/fact":
                    f = (parse_qs(u.query).get("f") or [""])[0]
                    try:
                        full = _safe_path(vault, f)
                    except ApiError:                 # hors vault, .git, octet nul : 404 propre
                        self._send(404, "not found"); return
                    if not os.path.isfile(full):
                        self._send(404, "not found"); return
                    _, body = bv.parse_md(full)
                    self._send(200, body, "text/markdown; charset=utf-8")
                elif u.path == "/search":
                    q = (parse_qs(u.query).get("q") or [""])[0].strip().lower()
                    facts, _ = bv.collect_facts(vault, include_body=True)
                    res = []
                    for f in facts:
                        hay = " ".join((f["name"], f["description"], f["body"])).lower()
                        if q and q in hay:
                            res.append({k: f[k] for k in ("file", "name", "description", "type", "path", "local")})
                    self._send(200, json.dumps(res, ensure_ascii=False),
                               "application/json; charset=utf-8")
                elif u.path.startswith("/api/"):
                    self._ok(self._api_get(u.path[len("/api/"):], vault, u.query))
                else:
                    self._send(404, "not found")
            except ApiError as e:
                self._fail(e.status, e.message)
            except vue_actions.ActionError as e:
                self._fail(e.status, e.message)
            except OSError:
                self._fail(500, "lecture impossible sur le disque")
            except Exception:
                self._fail(500, "erreur interne")

        def _json_body(self):
            n = max(0, int(self.headers.get("Content-Length") or 0))
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw or b"{}")

        def _require_token(self):
            if not secrets.compare_digest(self.headers.get("X-SM-Token") or "", token):
                raise ApiError(403, "jeton manquant ou invalide")

        def _ok(self, data):
            self._send(200, json.dumps(data, ensure_ascii=False),
                       "application/json; charset=utf-8")

        def _action(self, nom, vault, data):
            rel = data.get("file")
            if nom == "corriger-lint":
                return vue_actions.corriger_lint(vault)
            if not isinstance(rel, str):
                raise ApiError(400, "fait manquant")
            if nom == "garder-mienne":
                return vue_actions.garder_mienne(vault, rel, ecraser=data.get("ecraser") is True)
            if nom == "garder-equipe":
                return vue_actions.garder_equipe(vault, rel)
            if nom == "garder-suppression":
                return vue_actions.garder_suppression(vault, rel, ecraser=data.get("ecraser") is True)
            return vue_actions.marquer_revu(vault, rel)

        def do_POST(self):
            if not self._host_ok():
                return
            u = urlparse(self.path)
            try:
                vault = self._vault(u.query)
                if u.path == "/api/similar":                 # requête en lecture : pas de jeton
                    self._ok(similar(vault, self._json_body()))
                    return
                self._require_token()
                if u.path == "/api/fact":
                    self._ok(create_fact(vault, self._json_body()))
                elif u.path == "/api/rename-domain":
                    d = self._json_body()
                    self._ok(rename_domain(vault, d.get("old"), d.get("new")))
                elif u.path.startswith("/api/action/") and u.path[len("/api/action/"):] in ACTIONS:
                    d = self._json_body()
                    if not isinstance(d, dict):
                        raise ApiError(400, "corps JSON invalide")
                    self._ok(self._action(u.path[len("/api/action/"):], vault, d))
                else:
                    self._fail(404, "not found")
            except (ApiError, vue_actions.ActionError) as e:
                self._fail(e.status, e.message)
            except OSError as e:
                self._fail(400, _oserror_message(e))
            except ValueError as e:
                self._fail(400, "erreur: %s" % e)
            except Exception:
                self._fail(500, "erreur interne")

        def do_PUT(self):
            if not self._host_ok():
                return
            u = urlparse(self.path)
            try:
                vault = self._vault(u.query)
                self._require_token()
                if u.path == "/api/fact":
                    f = (parse_qs(u.query).get("f") or [""])[0]
                    self._ok(update_fact(vault, f, self._json_body()))
                else:
                    self._fail(404, "not found")
            except ApiError as e:
                self._fail(e.status, e.message)
            except OSError as e:
                self._fail(400, _oserror_message(e))
            except ValueError as e:
                self._fail(400, "erreur: %s" % e)
            except Exception:
                self._fail(500, "erreur interne")

        def do_DELETE(self):
            if not self._host_ok():
                return
            u = urlparse(self.path)
            try:
                vault = self._vault(u.query)
                self._require_token()
                if u.path == "/api/fact":
                    f = (parse_qs(u.query).get("f") or [""])[0]
                    self._ok(delete_fact(vault, f))
                else:
                    self._fail(404, "not found")
            except ApiError as e:
                self._fail(e.status, e.message)
            except OSError as e:
                self._fail(400, _oserror_message(e))
            except ValueError as e:
                self._fail(400, "erreur: %s" % e)
            except Exception:
                self._fail(500, "erreur interne")

        def log_message(self, *a):
            pass

    return Handler


def projet_template(assets_dir):
    """Gabarit du mode --projet : index.html du dossier d'assets."""
    return os.path.join(assets_dir, "index.html")


def main():
    args = sys.argv[1:]
    if args and args[0] == "--projet":
        projet, assets = args[1], args[2]
        port = int(args[3]) if len(args) > 3 else 0
        vaults = vue_vaults.vaults_du_projet(projet)
        if not vaults:
            print("aucun vault pour ce projet", file=sys.stderr)
            sys.exit(1)
        template = projet_template(assets)
        handler = make_handler(vaults, template, assets)
    else:
        vault, template = args[0], args[1]
        port = int(args[2]) if len(args) > 2 else 0
        handler = make_handler(vault, template)
    httpd = HTTPServer(("127.0.0.1", port), handler)
    print("http://127.0.0.1:%d" % httpd.server_address[1])
    httpd.serve_forever()


if __name__ == "__main__":
    main()

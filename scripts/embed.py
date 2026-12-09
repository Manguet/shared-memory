#!/usr/bin/env python3
"""Recherche mémoire : embeddings locaux OPTIONNELS + hybride grep.

Cœur pur et testable : `embed_fn` est INJECTÉ (aucun import fastembed au niveau module).
embed_fn(list[str]) -> list[list[float]]. Si embed_fn is None, `search` (Task 4) retombe
sur le grep et signale vector_inactive.
"""
import hashlib
import json
import math
import os
import re
import unicodedata

# Réponse courte de search_memory : chaque appel coûte des tokens à Claude.
K_DEFAUT = 5
# Seuils calibrés sur une mémoire réelle (20 faits, 20 questions reformulées) : le bon fait avait
# toujours un score >= 0.31 et à moins de 0.08 du premier résultat.
ECART_MAX = 0.10      # un résultat plus loin que ça derrière le meilleur est du bruit
PLANCHER = 0.20       # meilleur score sous ce seuil : rien de pertinent, ne rien renvoyer


def fact_text(fact):
    """Texte embeddé/hashé d'un fait : name + description + body."""
    return "\n".join((fact.get("name", ""), fact.get("description", ""), fact.get("body", "")))


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_store(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_store(path, store):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(store, f)
    os.replace(tmp, path)


def refresh_store(facts, store, embed_fn):
    """Store à jour {file: {hash, vec}} ; ne (ré)embedde que les hash changés (lazy).
    Les faits disparus sortent du store. embed_fn(list[str]) -> list[list[float]]."""
    fresh, to_embed, keys = {}, [], []
    for fact in facts:
        h = content_hash(fact_text(fact))
        prev = store.get(fact["file"])
        if prev and prev.get("hash") == h and "vec" in prev:
            fresh[fact["file"]] = prev
        else:
            to_embed.append(fact_text(fact))
            keys.append((fact["file"], h))
    if to_embed:
        vecs = embed_fn(to_embed)
        for (file, h), vec in zip(keys, vecs):
            fresh[file] = {"hash": h, "vec": [float(x) for x in vec]}
    return fresh


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return 0.0 if na == 0 or nb == 0 else dot / (na * nb)


def semantic_topk(query_vec, store, k):
    """Top-k (file, score) par cosine décroissant. Vectorisé via numpy si dispo (rapide à
    grande échelle ; le cosine pur Python coûte ~550 ms sur ~9000 vecteurs), sinon pur Python."""
    items = [(f, rec["vec"]) for f, rec in store.items() if "vec" in rec]
    if not items:
        return []
    try:
        import numpy as np
        files = [f for f, _ in items]
        mat = np.asarray([v for _, v in items], dtype=np.float32)      # (n, d)
        q = np.asarray(query_vec, dtype=np.float32)                    # (d,)
        denom = np.linalg.norm(mat, axis=1) * np.linalg.norm(q)
        sims = np.divide(mat @ q, denom, out=np.zeros(len(items), dtype=np.float32),
                         where=denom > 0)
        top = np.argsort(-sims, kind="stable")[:k]
        return [(files[i], float(sims[i])) for i in top]
    except Exception:
        scored = [(f, cosine(query_vec, v)) for f, v in items]
        scored.sort(key=lambda t: t[1], reverse=True)
        return scored[:k]


def grep_matches(query, facts):
    """Fichiers dont name+description+body contient `query` (insensible casse).
    Même logique que /search du viewer (serve-viewer.py)."""
    q = (query or "").strip().lower()
    if not q:
        return []
    out = []
    for f in facts:
        hay = " ".join((f.get("name", ""), f.get("description", ""), f.get("body", ""))).lower()
        if q in hay:
            out.append(f["file"])
    return out


_MOTS_VIDES = set("""le la les un une des de du au aux et ou en on je tu il elle nous vous ils
elles ce ces cet cette ca que qui quoi quel quelle quels quelles dont pour par sur sous dans avec
sans pas ne plus est sont etre avoir faut peut peux comment pourquoi quand combien mon ma mes ton
ta tes son sa ses notre nos votre vos leur leurs est-ce qu y a the and for with""".split())

_SUFFIXES = ("ements", "ement", "ations", "ation", "ers", "er", "es", "s", "x")


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower())
                   if unicodedata.category(c) != "Mn")


def _racines(query):
    """Racines des mots utiles d'une question : sans accents, sans mots vides, suffixes courants
    retirés (relancer -> relanc, paniers -> pani). Rapprochement grossier mais sans dépendance."""
    out = []
    for mot in re.findall(r"[a-z0-9]+", _sans_accents(query or "")):
        if len(mot) < 3 or mot in _MOTS_VIDES:
            continue
        for suf in _SUFFIXES:
            if mot.endswith(suf) and len(mot) - len(suf) >= 4:
                mot = mot[: -len(suf)]
                break
        if mot not in out:
            out.append(mot)
    return out


def keyword_matches(query, facts):
    """Repli sans fastembed : faits classés par nombre de mots de la question retrouvés
    (nom, description, corps). Les correspondances exactes de la phrase passent devant."""
    exacts = grep_matches(query, facts)
    racines = _racines(query)
    scores = []
    for i, f in enumerate(facts):
        if f["file"] in exacts:
            continue
        hay = _sans_accents(" ".join((f.get("name", ""), f.get("description", ""),
                                      f.get("body", ""))))
        n = sum(1 for r in racines if r in hay)
        if n:
            scores.append((-n, i, f["file"]))
    return exacts + [fp for _, _, fp in sorted(scores)]


def _pointer(fact, score):
    return {"file": fact["file"], "name": fact.get("name", ""), "score": score}


def search(query, facts, store, embed_fn, k=K_DEFAUT):
    """Recherche hybride -> {"results": [pointeurs], "vector_inactive": bool}.

    Pointeur compact {file, name, score} : le chemin se déduit du fichier.
    - embed_fn None : repli par mots-clés (keyword_matches), vector_inactive=True.
    - embed_fn fourni : top-k sémantique, sans les résultats à plus de ECART_MAX du meilleur ni
      rien si le meilleur est sous PLANCHER, PUIS union des matches grep exacts (exhaustivité :
      un terme exact présent n'est jamais raté).
    Ne renvoie JAMAIS de body : l'outil aiguille, le fait est la source.
    """
    by_file = {f["file"]: f for f in facts}
    if embed_fn is None:
        files = keyword_matches(query, facts)[:k]
        return {"results": [_pointer(by_file[fp], None) for fp in files if fp in by_file],
                "vector_inactive": True}
    qvec = embed_fn([query])[0]
    top = semantic_topk(qvec, store, k)
    meilleur = top[0][1] if top else 0.0
    ordered, seen = [], set()
    if meilleur >= PLANCHER:
        for file, score in top:
            if score < meilleur - ECART_MAX:
                break
            if file in by_file and file not in seen:
                ordered.append(_pointer(by_file[file], round(score, 2)))
                seen.add(file)
    for fp in grep_matches(query, facts):
        if fp in by_file and fp not in seen:
            ordered.append(_pointer(by_file[fp], None))
            seen.add(fp)
    return {"results": ordered, "vector_inactive": False}


def find_similar(text, facts, store, embed_fn, threshold=0.80, k=3, exclude=None):
    """Quasi-doublons sémantiques d'un `text` candidat : pointeurs des faits dont le cosine ≥ seuil
    (hors `exclude`), top k, triés par score. Jamais de body. embed_fn None -> vector_inactive."""
    if embed_fn is None:
        return {"similar": [], "vector_inactive": True}
    by_file = {f["file"]: f for f in facts}
    qvec = embed_fn([text])[0]
    out = []
    for file, score in semantic_topk(qvec, store, k + 5):
        if file == exclude or file not in by_file:
            continue
        if score < threshold:
            break
        out.append(_pointer(by_file[file], round(score, 4)))
        if len(out) >= k:
            break
    return {"similar": out, "vector_inactive": False}


# Modèle multilingue (FR inclus), 384 dims, ~225 Mo, local, sans préfixe spécial.
EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def load_fastembed_embed_fn():
    """Renvoie un embed_fn fastembed, ou None si fastembed indisponible.
    Import GARDÉ : aucune dépendance au niveau module ; ne lève jamais."""
    try:
        from fastembed import TextEmbedding
    except Exception:
        return None
    try:
        # cache PERSISTANT (sinon fastembed télécharge dans /tmp, effacé au reboot → re-download)
        cache = os.path.join(os.path.expanduser("~"), ".shared-memory", "models")
        os.makedirs(cache, exist_ok=True)
        model = TextEmbedding(model_name=EMBED_MODEL, cache_dir=cache)  # multilingue, local
    except Exception:
        return None
    def embed_fn(texts):
        return [[float(x) for x in v] for v in model.embed(list(texts))]
    return embed_fn

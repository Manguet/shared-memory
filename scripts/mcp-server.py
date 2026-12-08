#!/usr/bin/env python3
"""Serveur MCP (stdio) exposant `search_memory` pour Claude Code.

Renvoie des POINTEURS de faits (jamais de body) : l'outil aiguille, le fait est la source.
Sémantique optionnelle (fastembed) ; fallback grep si absente (vector_inactive=true).
JSON-RPC 2.0 minimal, newline-delimited, stdlib pur.
"""
import importlib.util
import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bv = _load("build_viewer", "build-viewer.py")
embed = _load("embed", "embed.py")
paths = _load("sm_paths", "sm_paths.py")
service_poste = _load("sm_service", "sm_service.py")

PROTOCOL_VERSION = "2025-06-18"
TOOL = {
    "name": "search_memory",
    "description": (
        "Cherche des FAITS dans la mémoire d'équipe du projet. Appelle-le AVANT de lire l'index "
        "ou les faits : il renvoie peu de POINTEURS (file, name, score), JAMAIS le contenu, puis "
        "lis seulement le ou les faits pointés avant d'affirmer quoi que ce soit (l'outil "
        "aiguille, le fait est la source). Une liste vide veut dire : rien de pertinent. Si "
        "vector_inactive=true, la recherche sémantique est inactive (repli par mots-clés) : "
        "signale-le à l'utilisateur et propose /memory-doctor pour l'activer."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Termes ou question."},
            "k": {"type": "integer", "description": "Nb max de pointeurs (défaut 5).",
                  "default": embed.K_DEFAUT},
        },
        "required": ["query"],
    },
}


def handle_request(req, runner):
    """Dispatch JSON-RPC. `runner(query, k) -> dict` exécute la recherche (injecté → testable).
    Renvoie un dict réponse, ou None pour une notification (pas de réponse)."""
    method = req.get("method")
    rid = req.get("id")
    if method == "initialize":
        client_pv = (req.get("params") or {}).get("protocolVersion", PROTOCOL_VERSION)
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": client_pv,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "shared-memory", "version": "0.1.0"},
        }}
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": [TOOL]}}
    if method == "tools/call":
        params = req.get("params") or {}
        if params.get("name") != "search_memory":
            return {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32602, "message": "unknown tool"}}
        args = params.get("arguments") or {}
        k = max(1, int(args.get("k", embed.K_DEFAUT) or embed.K_DEFAUT))
        try:
            out = runner(args.get("query", ""), k)
        except Exception as e:
            return {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32603, "message": "search failed: %s" % e}}
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}]
        }}
    if rid is None:
        return None
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": "method not found: %s" % method}}


def build_context():
    """Résout le vault du projet courant. Renvoie {'slug','vault','projet'} ou {'error': ...}."""
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    s = paths.slug(project_dir)
    vault = paths.vault_clone_for_dir(project_dir)
    if not vault or not os.path.isdir(vault):
        return {"error": "vault introuvable pour ce projet ; lance /memory-setup."}
    return {"slug": s, "vault": vault, "projet": project_dir}


def run_search(ctx, query, k):
    """Repli local quand le service du poste ne répond pas : mots-clés seulement. Ne charge
    jamais le modèle dans la session (~700 Mo), c'est le rôle du service partagé."""
    facts, _ = bv.collect_facts(ctx["vault"], include_body=True)
    return embed.search(query, facts, {}, None, k)


def recherche(ctx, query, k, service=None, attente=10.0, pas=0.25):
    """search_memory : passe par le service de recherche du poste (modèle chargé une fois pour
    toutes les sessions). S'il démarre, l'attend jusqu'à `attente` secondes (chargement du modèle
    à froid), sinon se replie sur la recherche locale par mots-clés."""
    if "error" in ctx:
        return {"results": [], "vector_inactive": True, "error": ctx["error"]}
    service = service or service_poste
    pret = service.assurer_service(service_poste.version_plugin())
    if not pret:
        fin = time.time() + attente
        while time.time() < fin and not service.ping():
            time.sleep(pas)
    rep = service.interroger(ctx["projet"], query, k, timeout=max(1.0, attente))
    if rep is not None:
        return rep
    return run_search(ctx, query, k)


def main():
    ctx = build_context()
    if "error" not in ctx:
        try:   # démarre le service du poste dès l'ouverture de la session
            service_poste.assurer_service(service_poste.version_plugin())
        except Exception:
            pass

    def runner(query, k):
        return recherche(ctx, query, k)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        resp = handle_request(req, runner)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

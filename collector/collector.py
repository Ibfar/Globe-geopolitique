"""Collecte GDELT -> Supabase. Lancé toutes les 15 minutes par GitHub Actions.

Variables d'environnement (secrets GitHub) :
  SUPABASE_URL          https://xxxx.supabase.co
  SUPABASE_SECRET_KEY   clé secrète (sb_secret_…) ou ancienne clé service_role (eyJ…)
  MIN_SOURCES           (facultatif) nombre minimal de sources, 5 par défaut
"""
import json
import os
import re
import sys

import httpx

import gdelt


def clean_key(raw: str) -> str:
    """Enlève espaces et retours à la ligne collés par erreur, et vérifie la forme de la clé."""
    key = re.sub(r"\s+", "", raw)
    if not key.isascii() or not (key.startswith("sb_secret_") or key.startswith("eyJ")):
        raise RuntimeError(
            "La clé SUPABASE_SECRET_KEY semble mal copiée : elle doit commencer par sb_secret_ "
            f"(ou eyJ pour une ancienne clé), fait ici {len(key)} caractères et "
            + ("contient des caractères spéciaux (points de masquage ?)." if not key.isascii() else "ne commence pas comme prévu.")
            + " Recopiez-la avec le bouton de copie de Supabase (Settings > API Keys).")
    return key


def supabase_rpc(client: httpx.Client, fn: str, payload: dict):
    url = os.environ["SUPABASE_URL"].rstrip("/") + f"/rest/v1/rpc/{fn}"
    key = clean_key(os.environ["SUPABASE_SECRET_KEY"])
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):  # ancienne clé au format JWT
        headers["Authorization"] = f"Bearer {key}"
    r = client.post(url, headers=headers, content=json.dumps(payload, ensure_ascii=False), timeout=60)
    if r.status_code >= 300:
        raise RuntimeError(f"Supabase {fn} -> HTTP {r.status_code} : {r.text[:300]}")
    return r.json() if r.content else None


def main() -> int:
    for v in ("SUPABASE_URL", "SUPABASE_SECRET_KEY"):
        if not os.environ.get(v):
            print(f"Variable manquante : {v} (à ajouter dans les secrets GitHub)")
            return 1
    cfg = dict(gdelt.DEFAULT_CFG, min_sources=int(os.environ.get("MIN_SOURCES") or 5))
    with httpx.Client(follow_redirects=True) as client:
        try:
            stamp, raw = gdelt.fetch_latest_export(client)
            props = gdelt.cluster(gdelt.parse_rows(raw), cfg)
            res = supabase_rpc(client, "ingest_proposals", {"p_stamp": stamp, "p_props": props})
            print(f"Lot {stamp} : {len(props)} candidates ->", res)
            return 0
        except Exception as e:
            print("Échec de la collecte :", e)
            try:
                supabase_rpc(client, "log_poll_error", {"p_error": str(e)})
            except Exception as e2:
                print("Impossible d'enregistrer l'erreur :", e2)
            return 1


if __name__ == "__main__":
    sys.exit(main())

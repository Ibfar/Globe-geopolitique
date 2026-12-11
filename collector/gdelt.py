"""Collecteur GDELT 2.0 : transforme le fichier « events » publié toutes les 15 minutes
en propositions d'événements regroupées par lieu et par type d'action.

Rien n'est publié automatiquement : tout arrive avec le statut « pending ».
"""
import csv
import io
import json
import math
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import httpx

LASTUPDATE_URL = "http://data.gdeltproject.org/gdeltv2/lastupdate.txt"

# Codes racine CAMEO -> (libellé FR, catégorie suggérée)
CAMEO = {
    "01": ("Déclaration publique", "diplo"),
    "02": ("Appel / demande", "diplo"),
    "03": ("Intention de coopérer", "diplo"),
    "04": ("Consultations / rencontre", "diplo"),
    "05": ("Coopération diplomatique", "diplo"),
    "06": ("Coopération matérielle", "eco"),
    "07": ("Aide fournie", "diplo"),
    "08": ("Concession", "diplo"),
    "09": ("Enquête", "diplo"),
    "10": ("Exigence", "diplo"),
    "11": ("Désapprobation", "diplo"),
    "12": ("Rejet", "diplo"),
    "13": ("Menace", "conflit"),
    "14": ("Manifestation", "social"),
    "15": ("Démonstration de force", "conflit"),
    "16": ("Dégradation des relations", "diplo"),
    "17": ("Coercition", "conflit"),
    "18": ("Agression", "conflit"),
    "19": ("Combats", "conflit"),
    "20": ("Violence de masse", "conflit"),
}

# Colonnes du fichier export GDELT 2.0 (61 colonnes, séparées par des tabulations)
C = dict(
    id=0, day=1, a1=6, a1cc=7, a2=16, a2cc=17, root_flag=25, code=26, root=28, quad=29,
    goldstein=30, mentions=31, sources=32, articles=33, tone=34,
    geo_type=51, geo_name=52, geo_cc=53, lat=56, lon=57, feature=58, added=59, url=60,
)


def _f(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _get(client: httpx.Client, url: str, timeout: int) -> httpx.Response:
    """Essaie d'abord en https, puis en http. Lève une erreur lisible en cas d'échec."""
    https = url.replace("http://", "https://", 1)
    last = None
    for u in dict.fromkeys([https, url]):
        try:
            r = client.get(u, timeout=timeout, follow_redirects=True,
                           headers={"User-Agent": "globe-geopolitique/1.0"})
            if r.status_code == 200:
                return r
            last = f"{u} -> HTTP {r.status_code}"
        except httpx.HTTPError as e:
            last = f"{u} -> {type(e).__name__}: {e}"
    raise RuntimeError(f"GDELT injoignable ({last})")


def fetch_latest_export(client: httpx.Client) -> tuple[str, bytes]:
    """Renvoie (horodatage GDELT, contenu CSV brut) du dernier lot de 15 minutes."""
    txt = _get(client, LASTUPDATE_URL, 30).text
    lines = [l for l in txt.splitlines() if l.strip().endswith(".export.CSV.zip")]
    if not lines:
        raise RuntimeError(f"Réponse inattendue de lastupdate.txt : {txt[:120]!r}")
    url = lines[0].split()[-1]
    base = url.rsplit("/", 1)[0]
    t0 = datetime.strptime(url.rsplit("/", 1)[-1].split(".")[0], "%Y%m%d%H%M%S")
    # Un lot annoncé est parfois absent (404) : on recule de 15 min, jusqu'à 2 heures.
    errors = []
    for i in range(9):
        stamp = (t0 - timedelta(minutes=15 * i)).strftime("%Y%m%d%H%M%S")
        try:
            r = _get(client, f"{base}/{stamp}.export.CSV.zip", 120)
            break
        except RuntimeError as e:
            errors.append(str(e))
    else:
        raise RuntimeError("Aucun lot GDELT disponible sur les 2 dernières heures. " + errors[0])
    data = r.content
    if not data.startswith(b"PK"):
        raise RuntimeError(f"Le fichier reçu n'est pas un zip ({r.url}, type {r.headers.get('content-type')}, "
                           f"début : {data[:80]!r})")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        raw = z.read(z.namelist()[0])
    return stamp, raw


def parse_rows(raw: bytes):
    reader = csv.reader(io.StringIO(raw.decode("utf-8", "replace")), delimiter="\t")
    for r in reader:
        if len(r) < 61:
            continue
        yield r


def cluster(rows, cfg) -> list[dict]:
    """Regroupe les lignes GDELT en propositions candidates."""
    groups = defaultdict(lambda: dict(rows=0, sources=0, articles=0, mentions=0, gold=10.0,
                                      tone=0.0, urls=[], actors=defaultdict(int)))
    meta = {}
    for r in rows:
        root = r[C["root"]][:2]
        if root not in cfg["roots"]:
            continue
        lat, lon = _f(r[C["lat"]], None), _f(r[C["lon"]], None)
        if lat is None or lon is None or (lat == 0 and lon == 0):
            continue
        # Type 1 = pays entier : trop vague pour un point précis, sauf si on l'autorise
        if r[C["geo_type"]] == "1" and not cfg["allow_country_level"]:
            continue
        place_key = r[C["feature"]] or f"{round(lat, 1)}:{round(lon, 1)}"
        day = r[C["day"]]
        key = f"{day}|{root}|{place_key}"
        g = groups[key]
        g["rows"] += 1
        g["sources"] += int(_f(r[C["sources"]]))
        g["articles"] += int(_f(r[C["articles"]]))
        g["mentions"] += int(_f(r[C["mentions"]]))
        g["gold"] = min(g["gold"], _f(r[C["goldstein"]]))
        g["tone"] += _f(r[C["tone"]])
        u = r[C["url"]]
        if u and u not in g["urls"] and len(g["urls"]) < 8:
            g["urls"].append(u)
        for a in (r[C["a1"]], r[C["a2"]]):
            if a:
                g["actors"][a.title()] += 1
        meta[key] = dict(root=root, lat=lat, lon=lon, place=r[C["geo_name"]], cc=r[C["geo_cc"]],
                         day=day, added=r[C["added"]])
    out = []
    for key, g in groups.items():
        if g["sources"] < cfg["min_sources"]:
            continue
        m = meta[key]
        label, cat = CAMEO[m["root"]]
        actors = [a for a, _ in sorted(g["actors"].items(), key=lambda x: -x[1])[:3]]
        out.append(dict(
            key=key, root=m["root"], cameo_label=label, category=cat,
            lat=m["lat"], lon=m["lon"], place=m["place"], country=m["cc"],
            day=m["day"], first_seen=_ts(m["added"]),
            title=f"{label} · {m['place'].split(',')[0]}",
            actors=actors, sources=g["sources"], articles=g["articles"], mentions=g["mentions"],
            goldstein=g["gold"], tone=round(g["tone"] / max(g["rows"], 1), 2),
            urls=g["urls"], severity=suggest_severity(g["sources"], g["gold"]),
        ))
    out.sort(key=lambda p: -score(p))
    return out[: cfg["max_per_batch"]]


def suggest_severity(sources: int, goldstein: float) -> int:
    s = 1 + math.log2(max(sources, 1)) / 1.6  # 5 sources ≈ 2,5 ; 40 sources ≈ 4,3
    if goldstein <= -9:
        s += 1
    elif goldstein <= -6:
        s += 0.5
    return int(max(1, min(5, round(s))))


def score(p: dict) -> float:
    """Ordre de la file de validation : volume médiatique puis gravité de l'action."""
    return p["sources"] * 2 + p["articles"] * 0.2 + max(0.0, -p["goldstein"]) * 3


def _ts(added: str) -> str:
    try:
        return datetime.strptime(added, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        return datetime.now(timezone.utc).isoformat()


DEFAULT_CFG = dict(
    roots={"04", "05", "06", "07", "13", "14", "15", "16", "17", "18", "19", "20"},
    min_sources=5,
    allow_country_level=False,
    max_per_batch=40,
)


if __name__ == "__main__":
    # Test manuel : python gdelt.py -> affiche les 10 premières propositions du dernier lot
    with httpx.Client() as c:
        stamp, raw = fetch_latest_export(c)
    props = cluster(parse_rows(raw), DEFAULT_CFG)
    print(stamp, len(props), "propositions")
    print(json.dumps(props[:10], ensure_ascii=False, indent=2))

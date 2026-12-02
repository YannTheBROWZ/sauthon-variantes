#!/usr/bin/env python3
"""Relève la taille d'origine des photos affichées par la popup (dist/data.json).

Le format 800 px du site (large_default) entoure de blanc une photo plus petite que lui. build_data.py a donc besoin de
la taille d'origine pour choisir le grand format de chaque photo (voir grandes_photos).
Usage : python3 fetch_photos.py          → input/photos.json : seulement les photos pas encore relevées
        python3 fetch_photos.py --tout   → toutes
Poli avec le site : 4 requêtes à la fois au plus, une reprise par photo, arrêt après 15 échecs de suite. Une seule lecture
partielle par photo (48 Ko), puis un en-tête. Une photo sans réponse n'est pas écrite : la popup s'en tient au format moyen.
"""
import concurrent.futures as cf
import datetime
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = "Mozilla/5.0 (compatible; catalogue-popup/1.0)"
PARALLELE = 4
ECHECS_MAX = 15
SORTIE = os.path.join(HERE, "input", "photos.json")
stop = False


def adresse(i, fmt=""):
    """Chemin direct du fichier (le même que imgUrl dans widget.js) : le site y sert du WebP."""
    return "https://www.sauthon.com/img/p/%s/%s%s.jpg" % ("/".join(str(i)), i, fmt)


def lire(url, methode="GET", plage=None):
    h = {"User-Agent": AGENT, "Accept": "image/webp,image/*;q=0.8"}
    if plage:
        h["Range"] = "bytes=0-%d" % (plage - 1)
    with urllib.request.urlopen(urllib.request.Request(url, headers=h, method=methode), timeout=40) as r:
        return r.read()


def dimensions(b):
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        if b[12:16] == b"VP8 ":
            w, h = struct.unpack("<HH", b[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if b[12:16] == b"VP8L":
            n = struct.unpack("<I", b[21:25])[0]
            return (n & 0x3FFF) + 1, ((n >> 14) & 0x3FFF) + 1
        if b[12:16] == b"VP8X":
            return int.from_bytes(b[24:27], "little") + 1, int.from_bytes(b[27:30], "little") + 1
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    if b[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(b):
            m = b[i + 1]
            if b[i] != 0xFF:
                i += 1
            elif m in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", b[i + 5:i + 9])
                return w, h
            elif m in (0x01, 0xD8) or 0xD0 <= m <= 0xD7:
                i += 2
            else:
                i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    raise ValueError("format d'image inconnu")


def releve(i):
    """→ (photo, [largeur, hauteur, 1 si le format 800 px existe]) ou (photo, "erreur")."""
    err = ""
    for essai in range(2):
        if stop:
            return i, "arrêté"
        try:
            w, h = dimensions(lire(adresse(i), plage=49152))
            grand = 1
            try:
                lire(adresse(i, "-large_default"), "HEAD")
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                grand = 0
            return i, [w, h, grand]
        except urllib.error.HTTPError as e:
            err = "HTTP %d" % e.code
            if e.code == 404:  # photo retirée : inutile d'insister
                return i, err
        except Exception as e:
            err = "%s: %s" % (type(e).__name__, e)
        if essai == 0:
            time.sleep(2)
    return i, err


def affichees(data):
    ids = {p[8] for p in data["p"]} | {c[6] for c in data["c"]}
    tuiles = [a[2] for a in data["am"]] + [x[0] for x in data["lk"].values()] + [x[0] for l in data["la"].values() for x in l.values()]
    return {i for i in ids | {t[0] for l in tuiles for t in l} if i}


def main():
    global stop
    ids = affichees(json.load(open(os.path.join(HERE, "..", "dist", "data.json"), encoding="utf-8")))
    vu = json.load(open(SORTIE, encoding="utf-8"))["photos"] if os.path.exists(SORTIE) else {}
    reste = sorted(i for i in ids if "--tout" in sys.argv or str(i) not in vu)
    rates, suite, t0 = {}, 0, time.time()
    with cf.ThreadPoolExecutor(PARALLELE) as ex:
        for n, (i, r) in enumerate(ex.map(releve, reste), 1):
            if isinstance(r, str):
                rates[i] = r
            else:
                vu[str(i)] = r
            suite = suite + 1 if isinstance(r, str) and r != "HTTP 404" else 0
            stop = stop or suite >= ECHECS_MAX
            if n % 100 == 0:
                print("  %d / %d (%.0f s)" % (n, len(reste), time.time() - t0), flush=True)
    vu = {k: vu[k] for k in sorted(vu, key=int) if int(k) in ids}  # les photos qui ne servent plus sortent du relevé
    doc = {"releve": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "photos": vu}
    with open(SORTIE + ".tmp", "w", encoding="utf-8") as f:
        f.write('{"releve": "%s", "photos": {\n' % doc["releve"] + ",\n".join('"%s": %s' % (k, json.dumps(v)) for k, v in vu.items()) + "\n}}\n")
    json.load(open(SORTIE + ".tmp", encoding="utf-8"))
    os.replace(SORTIE + ".tmp", SORTIE)
    print("%d photos affichées, %d relevées en %.0f s, %d sans réponse %s" % (len(ids), len(reste) - len(rates), time.time() - t0, len(rates), list(rates.items())[:5]))
    if stop:
        sys.exit("ERREUR : arrêt après %d échecs de suite" % ECHECS_MAX)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Relève les produits affichés sur les pages de collection de sauthon.com (celles de COLLECTION_URL et COLORIS_URL
dans build_data.py). La popup n'envoie vers une page de collection que si elle montre les meubles de la chambre ;
sinon « Découvrir » ouvre la fiche du lit.
Usage : python3 fetch_pages.py   → input/pages.json   (une page à la fois, une seconde entre deux)
"""
import datetime
import gzip
import json
import os
import re
import sys
import time
import urllib.request

import build_data as b

HERE = os.path.dirname(os.path.abspath(__file__))
SORTIE = os.path.join(HERE, "input", "pages.json")
AGENT = "Mozilla/5.0 (compatible; catalogue-popup/1.0)"


def lire(chemin):
    req = urllib.request.Request("https://www.sauthon.com" + chemin, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return raw.decode("utf-8", "ignore")


def main():
    ancien = json.load(open(SORTIE, encoding="utf-8"))["pages"] if os.path.exists(SORTIE) else {}
    urls = sorted({b.chemin(u) for u in list(b.COLLECTION_URL.values()) + list(b.COLORIS_URL.values())})
    pages, rates = {}, []
    for u in urls:
        try:
            pages[u] = sorted({int(x) for x in re.findall(r'data-id-product="(\d+)"', lire(u))})
        except Exception as e:  # page retirée ou site injoignable : on garde le relevé précédent
            rates.append("%s (%s)" % (u, e))
            if u in ancien:
                pages[u] = ancien[u]
        print("%4d  %s" % (len(pages.get(u, [])), u), flush=True)
        time.sleep(1)
    if len(rates) > len(urls) / 2:
        sys.exit("ERREUR : %d pages sur %d illisibles, rien n'est écrit : %s" % (len(rates), len(urls), rates[:3]))
    if rates:
        print("⚠ illisibles, relevé précédent gardé :", rates, file=sys.stderr)
    doc = {"releve": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "pages": pages}
    json.dump(doc, open(SORTIE + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    os.replace(SORTIE + ".tmp", SORTIE)


if __name__ == "__main__":
    main()

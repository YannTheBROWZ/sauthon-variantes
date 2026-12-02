#!/usr/bin/env python3
"""Relève la disponibilité affichée sur les fiches produit de sauthon.com (« Disponible - Expédié sous 72h »…).

Le flux produits ne la donne pas (tous les articles y sont « in_stock »). On interroge donc l'aperçu rapide
de PrestaShop, la même donnée que la fiche : POST /fr/index.php?controller=product, action=quickview.
Usage : python3 fetch_dispo.py            → input/dispo.json : produits de dist/data.json, plus ceux du relevé
                                            précédent encore dans le flux (un produit retiré parce qu'il n'était
                                            plus commandable doit pouvoir revenir)
        python3 fetch_dispo.py 3654 3032  → affiche seulement ces produits
Poli avec le site : 4 requêtes à la fois au plus, une reprise par produit, arrêt après 15 échecs de suite.
Sans réponse du site (réseau, erreur 5xx), la valeur du relevé précédent est gardée ; une fiche retirée (404) non.
"""
import concurrent.futures as cf
import datetime
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
URL = "https://www.sauthon.com/fr/index.php?controller=product"
AGENT = "Mozilla/5.0 (compatible; catalogue-popup/1.0)"
PARALLELE = 4
ECHECS_MAX = 15  # échecs de suite : le site ne répond plus, on arrête
SORTIE = os.path.join(HERE, "input", "dispo.json")
stop = False


def quickview(pid):
    body = urllib.parse.urlencode({"action": "quickview", "id_product": pid, "id_product_attribute": 0}).encode()
    for essai in range(2):
        if stop:
            return pid, {"err": "arrêté", "reseau": 1}
        try:
            req = urllib.request.Request(URL, data=body, headers={
                "User-Agent": AGENT, "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            p = json.loads(raw.decode("utf-8")).get("product") or {}
            if str(p.get("id_product") or p.get("id")) != str(pid):
                return pid, {"err": "autre produit (%s)" % (p.get("id_product") or p.get("id"))}
            return pid, {
                "a": p.get("availability"), "m": (p.get("availability_message") or "").strip(),
                "d": (p.get("delivery_information") or "").strip(), "q": p.get("quantity"),
                "o": int(bool(p.get("available_for_order"))), "t": p.get("name")}
        except urllib.error.HTTPError as e:
            err = {"err": "HTTP %d" % e.code}
            if e.code < 500 and e.code != 429:  # fiche retirée : inutile d'insister
                return pid, err
            err["reseau"] = 1
        except ValueError as e:  # réponse vide ou illisible : produit retiré
            err = {"err": "%s: %s" % (type(e).__name__, e)}
        except Exception as e:  # réseau
            err = {"err": "%s: %s" % (type(e).__name__, e), "reseau": 1}
        if essai == 0:
            time.sleep(2)
    return pid, err


def main():
    global stop
    ids = [int(x) for x in sys.argv[1:]]
    seul = bool(ids)
    avant = json.load(open(SORTIE, encoding="utf-8")) if os.path.exists(SORTIE) else {"produits": {}}
    if not ids:
        data = json.load(open(os.path.join(HERE, "..", "dist", "data.json"), encoding="utf-8"))
        flux = set(re.findall(r"<g:id>\s*(?:<!\[CDATA\[)?(\d+)", open(os.path.join(HERE, "input", "feed.xml"), encoding="utf-8", errors="ignore").read()))
        ids = sorted({p[0] for p in data["p"]} | {int(k) for k in avant["produits"] if k in flux})
    out, t0, suite = {}, time.time(), 0
    with cf.ThreadPoolExecutor(PARALLELE) as ex:
        for n, (pid, r) in enumerate(ex.map(quickview, ids), 1):
            out[str(pid)] = r
            suite = suite + 1 if "reseau" in r else 0
            stop = stop or suite >= ECHECS_MAX
            if n % 50 == 0:
                print("  %d / %d (%.0f s)" % (n, len(ids), time.time() - t0), flush=True)
    err = {k: v for k, v in out.items() if "err" in v}
    if seul:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    if stop or len(err) > max(10, len(ids) * 0.05):
        sys.exit("ERREUR : %d produits sur %d sans réponse%s, rien n'est écrit. Exemples : %s" % (len(err), len(ids), " (arrêt après %d échecs de suite)" % ECHECS_MAX if stop else "", list(err.items())[:3]))
    for k, v in err.items():
        prec = avant["produits"].get(k)
        if "reseau" in v and prec and "err" not in prec:
            out[k] = dict(prec, vu=prec.get("vu") or avant.get("releve", ""))  # valeur du relevé précédent, avec sa date
    doc = {"releve": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "produits": out}
    json.dump(doc, open(SORTIE + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    os.replace(SORTIE + ".tmp", SORTIE)
    groupes = {}
    for k, v in out.items():
        groupes.setdefault((v.get("a"), v.get("d"), v.get("m"), v.get("o")) if "err" not in v else ("ERREUR", v["err"], "", ""), []).append(k)
    print("%d produits en %.0f s" % (len(out), time.time() - t0))
    for g, l in sorted(groupes.items(), key=lambda x: -len(x[1])):
        print("%4d  %s   ex. %s" % (len(l), g, ", ".join(l[:6])))


if __name__ == "__main__":
    main()

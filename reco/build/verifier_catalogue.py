#!/usr/bin/env python3
"""Contrôle le catalogue de la popup avant publication (../dist/data.json, comparé à ../../docs/reco/catalogue.json).
Code de sortie 1 au moindre problème : la tâche s'arrête et le catalogue de la veille reste en ligne.
"""
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NOUVEAU = os.path.join(HERE, "..", "dist", "data.json")
EN_LIGNE = os.path.join(HERE, "..", "..", "docs", "reco", "catalogue.json")
CLES = ("v", "dv", "g", "c", "p", "ph", "am", "lk", "la", "hb", "ht", "di", "mat", "lin", "mlx")


def jour(t):
    return datetime.datetime.strptime(t, "%d/%m/%Y").date() if t else None


def main():
    erreurs = []
    d = json.load(open(NOUVEAU, encoding="utf-8"))
    avant = json.load(open(EN_LIGNE, encoding="utf-8")) if os.path.exists(EN_LIGNE) else None
    manque = [k for k in CLES if k not in d]
    if manque:
        erreurs.append("clés absentes : %s" % manque)
    p, g, c = d.get("p", []), d.get("g", []), d.get("c", [])
    if len(p) < 350 or len(g) < 50 or len(c) < 80:
        erreurs.append("catalogue trop petit : %d produits, %d gammes, %d coloris" % (len(p), len(g), len(c)))
    if avant and len(p) < 0.75 * len(avant["p"]):
        erreurs.append("produits : %d contre %d dans la version en ligne (flux incomplet ?)" % (len(p), len(avant["p"])))
    if len(d.get("am", [])) != 4:
        erreurs.append("ambiances : %d au lieu de 4" % len(d.get("am", [])))
    aujourd_hui = datetime.date.today()
    if jour(d.get("v")) and (aujourd_hui - jour(d["v"])).days > 1:
        erreurs.append("flux du %s : pas celui du jour" % d["v"])
    if not d.get("dv") or (aujourd_hui - jour(d["dv"])).days > 3:
        erreurs.append("disponibilité relevée le %s : plus de 3 jours" % d.get("dv"))
    connues = sum(1 for x in p if len(x) > 13 and x[13])
    if p and connues < 0.8 * len(p):
        erreurs.append("disponibilité connue pour %d produits sur %d seulement" % (connues, len(p)))
    taille = os.path.getsize(NOUVEAU)
    if taille > 300000:
        erreurs.append("fichier de %d octets (300 000 au plus)" % taille)
    print("Catalogue du %s : %d produits, %d gammes, %d coloris, disponibilité du %s (%d connues), %d octets"
          % (d.get("v"), len(p), len(g), len(c), d.get("dv"), connues, taille))
    if erreurs:
        sys.exit("ERREUR, catalogue non publié : " + " ; ".join(erreurs))
    print("Catalogue conforme.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Construit le catalogue compact de la popup « Votre chambre idéale vous attend » à partir du flux
produits Sauthon et de la table des coloris validée sur photo.

Usage : python3 build_data.py [--fetch]
  --fetch  télécharge le flux du jour (10 à 15 s) au lieu d'utiliser input/feed.xml

Entrées annexes (dossier input/) :
  ambiances.json  ambiances de la 1re question, photos des tuiles et ambiance de chaque coloris
  dispo.json      disponibilité relevée sur les fiches produit (fetch_dispo.py)
  pages.json      produits affichés sur les pages de collection (fetch_pages.py)
  photos.json     taille d'origine des photos affichées (fetch_photos.py)

Sortie : ../dist/data.json (lu par build.js) et un rapport de contrôle sur la sortie standard.
"""
import datetime
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
FEED_URL = "https://www.sauthon.com/fr/module/xmlfeeds/api?id=8"
NS = {"g": "http://base.google.com/ns/1.0"}

# Codes de teinte : échelle commune du questionnaire
TEINTES = ["Blanc", "Bois clair", "Bois doré ou foncé", "Gris", "Meuble coloré"]
TEINTE_CODE = {"Blanc": 0, "Bois clair": 1, "Bois doré / miel": 2, "Bois foncé": 2, "Gris": 3, "Couleur": 4}
# Touche de couleur : 1 = vert sauge, 2 = terracotta / caramel
ACCENT_CODE = {"sauge/vert": 1, "terracotta": 2, "caramel/ocre": 2}
# Couleurs de la question « Quelle(s) couleur(s) ? » (clés partagées avec widget.js, COLORS)
COULEURS = ["blanc", "clair", "fonce", "gris", "beige", "noir", "sauge", "kaki", "vert", "bleu", "violet", "rose", "corail",
            "terracotta", "caramel", "jaune", "marron"]
TEINTE_COULEUR = {"Blanc": "blanc", "Bois clair": "clair", "Bois doré / miel": "fonce", "Bois foncé": "fonce", "Gris": "gris"}
ACCENT_COULEUR = {"sauge/vert": "sauge", "terracotta": "terracotta", "caramel/ocre": "caramel"}


def couleur_du_texte(txt):
    """Couleur vive nommée dans un libellé (« Bleu nuit », « panneau arche vert sauge »…)."""
    t = norm(txt)
    for mot, cle in (("sauge", "sauge"), ("kaki", "kaki"), ("bleu", "bleu"), ("corail", "corail"), ("terracotta", "terracotta"),
                     ("caramel", "caramel"), ("ocre", "caramel"), ("rose", "rose"), ("jaune", "jaune"), ("moutarde", "jaune"),
                     ("vert", "vert"), ("tilleul", "vert"), ("argile", "terracotta"), ("noir", "noir"), ("beige", "beige"), ("lin", "beige")):
        if mot in t:
            return cle
    return None


def couleurs_coloris(c):
    """Couleurs d'un coloris : celles relevées sur photo (« couleurs »), sinon déduites de l'ancien codage."""
    if c.get("couleurs"):
        bad = [k for k in c["couleurs"] if k not in COULEURS]
        if bad:
            sys.exit("ERREUR : couleur inconnue %s pour %s / %s" % (bad, c["gamme"], c["coloris_commercial"]))
        return list(dict.fromkeys(c["couleurs"]))
    keys = []
    tc = c.get("teinte_client") or ""
    keys.append(TEINTE_COULEUR.get(tc) or (couleur_du_texte(c["coloris_commercial"]) if tc.startswith("Couleur") else None))
    sec = c.get("teinte_secondaire") or ""
    keys.append(next((v for k, v in TEINTE_COULEUR.items() if sec.startswith(k)), None) or (couleur_du_texte(sec + " " + c["coloris_commercial"]) if sec.startswith("Couleur") else None))
    keys.append(ACCENT_COULEUR.get(c.get("couleur_accent") or ""))
    return list(dict.fromkeys(k for k in keys if k))

# Familles : collections du flux regroupées (coloris éclatés en collections séparées)
FAMILY_PREFIX = [
    ("boreale", "BOREALE"), ("access", "ACCESS"), ("scandi", "SCANDI"), ("upchene", "UP"),
    ("smile", "SMILE"), ("loft", "LOFT"), ("paloma", "PALOMA"), ("mokka", "MOKKA"),
    ("eleonore", "ELEONORE"), ("pureblanc", "PURE"), ("naobois", "NAO"), ("joynaturel", "JOY NATUREL"),
    ("misterbouh", "MISTER BOUH"),
]
# Collections absentes de custom_label_3 : reconnues dans le titre (comparaison sans accents ni espaces)
TITLE_FAMILY = [("boheme", "BOHEME"), ("solene", "SOLENE"), ("newyork", "NEW YORK"), ("basile", "BASILE"), ("access", "ACCESS")]
LABELS = {
    "ACCESS": "Access", "ANTONIN": "Antonin", "ARCHE": "Arche", "ARTY": "Arty", "AZUR": "Azur",
    "BASIC": "Basic", "BOREALE": "Boréale", "CANNELLE": "Cannelle", "ELEONORE": "Éléonore",
    "FIRST": "First", "JOY NATUREL": "Joy", "LEAF": "Leaf", "LOFT": "Loft", "MELINEE": "Mélinée",
    "MILK": "Milk", "MOKKA": "Mokka", "MY LOVE": "My Love", "NAO": "Nao", "NATURE": "Nature",
    "NOVA": "Nova", "PALOMA": "Paloma", "SCANDI": "Scandi", "SERENA": "Serena", "SEVENTIES": "Seventies",
    "SMILE": "Smile", "TEDDY": "Teddy", "TOKYO": "Tokyo", "UP": "Up", "VANILLE": "Vanille",
    "ANGELE": "Angèle", "CAMILLE": "Camille", "MILANN": "Milann", "OPALINE": "Opaline", "ADELE": "Adèle",
    "ELODIE COULEUR": "Élodie", "ILOT BEBE": "Îlot bébé", "1ER PRIX BLANC": "1er prix", "MATELASSOMMIERS": "Matelas et sommiers",
    "PURE": "Pure", "PETIT MOBILIER": "Petit mobilier", "NAO": "Nao",
    "BOHEME": "Bohème", "SOLENE": "Solène", "NEW YORK": "New York", "BASILE": "Basile", "CHOCO": "Choco",
    "ESMEE": "Esmée", "PETIT COEUR": "Petit Cœur", "ECLIPSE": "Éclipse", "CELESTE": "Céleste", "PROMENONS NOUS": "Promenons-nous",
}
# Pages de collection relevées sur le site (menu « Collections », catégories) : sous /fr/page/collections-sauthon/,
# ou chemin complet. fetch_pages.py relève les produits qu'elles montrent (input/pages.json).
COLLECTION_URL = {
    "NATURE": "collection-nature", "AZUR": "collection-azur", "VANILLE": "collection-vanille",
    "CANNELLE": "collection-cannelle", "TOKYO": "collection-tokyo", "SEVENTIES": "collection-seventies",
    "ACCESS": "collection-access-bois-blanc", "ELEONORE": "collection-eleonore-kaki", "JAZZY": "collection-jazzy",
    "ARTY": "collection-arty", "ANTONIN": "collection-antonin", "SERENA": "collection-serena",
    "NOVA": "collection-nova", "HAPPY": "collection-happy", "OSLO": "collection-oslo",
    "LOFT": "collection-loft-blanc", "BOREALE": "collection-boreale", "PALOMA": "collection-paloma",
    "ARCHE": "/fr/261-arche", "MY LOVE": "/fr/260-my-love", "CHOCO": "/fr/293-choco", "BOHEME": "/fr/294-boheme",
    "MOKKA": "/fr/page/collection-mokka", "MELINEE": "/fr/page/collection-melinee",
}
# Coloris qui ont leur propre page (clé « GAMME / coloris »)
COLORIS_URL = {
    "ACCESS / Bois": "/fr/page/collection-access-bois", "PALOMA / Bois": "/fr/page/collection-paloma-bois",
    "LOFT / Bois": "collection-loft-bois",
}


def chemin(u):
    return u if not u or u.startswith("/") else "/fr/page/collections-sauthon/" + u


# Lits et packs tout barreaux (vérifiés sur photo le 30/11/2026) : en tête quand on demande « tout à barreaux »
TOUT_BARREAUX = {"2107", "3031", "3032", "3958", "3959", "3995", "3996"}
BABYPRICE = {"BASIC", "FIRST", "JOY NATUREL", "LEAF", "NAO", "SCANDI", "SMILE", "TEDDY", "UP"}
SISTERS = {"LEAF": 1, "NAO": 1, "TEDDY": 1, "CANNELLE": 2, "VANILLE": 2}
BOIS_CHAUD = {"MY LOVE", "ARTY", "TOKYO", "SEVENTIES", "ANTONIN", "ACCESS", "NOVA"}
# Armoires ouvertes, sans portes (v3)
ARMOIRE_OUVERTE = {"3132", "3136", "3128"}
# Commodes dont le plan est inclus mais sans description (même modèle que ses coloris frères) — à valider par Sauthon
PLAN_INCLUS = {"3025"}
# Kits de transformation non détectables par la description — à valider par Sauthon
KIT_LIT = {"4008": "3603"}
# Produits exclus : erreur de prix, support de couffin (contradiction de sécurité), cartes cadeau
EXCLUDE = {"2407", "3915"}
# Matelas de lit compatibles affichés sous les cartes chambre
MATELAS_LIT = {"60": "2274", "70": "11"}
LINGE_ACCENT = {1: "3244", 2: "3260"}
MATELAS_LANGER_EXCLUS = {"2628"}

TEXTILE_WORDS = r"parure|tour de lit|drap|gigoteuse|couverture|couvre|housse|taie|nid d|linge|rideau|sticker|tapis|peluche|doudou|coussin|plaid|édredon|edredon|ciel de lit|panière|paniere|trousseau|chausson|pyjama|body|bavoir"
FURN_WORDS = r"\b(lit|lits|commode|armoire|armoirette|berceau|couffin|parc|biblioth\w*|bureau|coiffeuse|sommier|matelas|langer|tiroir|kit|penderie|étagère|etagere|duo|trio|little big bed)\b"


def norm(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower())


def family_of(collection):
    n = norm(collection)
    if not n:
        return None
    for pre, fam in FAMILY_PREFIX:
        if n.startswith(pre):
            return fam
    return unicodedata.normalize("NFKD", collection).encode("ascii", "ignore").decode().upper().strip()


def money(s):
    v = re.sub(r"[^0-9.]", "", s or "")
    return round(float(v), 2) if v else 0.0


def img_id(url):
    m = re.search(r"sauthon\.com/(\d+)-", url or "")
    return int(m.group(1)) if m else 0


def clean_name(title):
    t = re.sub(r"\s+", " ", title).strip()
    letters = [ch for ch in t if ch.isalpha()]
    if letters and sum(ch.isupper() for ch in letters) / len(letters) > 0.8:
        t = t.lower()
        t = t[0].upper() + t[1:]
    rep = [
        # accents perdus des titres en capitales, coquilles et noms d'usine du flux
        (r"\bbebe\b", "bébé"), (r"\bevolutif\b", "évolutif"), (r"\ba langer\b", "à langer"), (r"\bdal integre\b", "avec dispositif à langer intégré"),
        (r"\bintegre\b", "intégré"), (r"\betagere", "étagère"), (r"\beponge\b", "éponge"), (r"\becru\b", "écru"), (r"\becossais\b", "écossais"),
        (r"\btioirs\b", "tiroirs"), (r"\b2 potes\b", "2 portes"), (r"\bhetre cendre\b", "hêtre cendré"), (r"\bchene\b", "chêne"), (r"\bEléonore\b", "Éléonore"),
        (r"\s*\broble romance\b", ""), (r"\bblanc extra\b", "blanc"), (r"\b15\s?kg\b", "15 kg"),
        (r"\bDipositif\b", "Dispositif"), (r"\blct\b", "lit combiné"), (r"\bs/roulettes\b", "sur roulettes"),
        (r"\bKit transf\b\.?", "Kit de transformation"), (r"\bcombine\b", "combiné"),
        (r"^Dispositif à langer", "Plan à langer"), (r"matelas sommiers$", ""),
        (r"\s+\.", "."), (r"\. ", ", "),
    ]
    for a, b in rep:
        t = re.sub(a, b, t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -–,")
    return t[0].upper() + t[1:] if t else t


def dims(desc):
    """Largeur et hauteur (cm) : format L x H x P relevé dans les descriptions."""
    d = re.sub(r"\s+", " ", desc or "")
    m = re.search(r"(\d{2,3}(?:[.,]\d+)?)\s*[x×]\s*(\d{2,3}(?:[.,]\d+)?)\s*[x×]\s*(\d{2,3}(?:[.,]\d+)?)", d)
    if not m:
        return 0, 0
    w, h = (int(round(float(v.replace(",", ".")))) for v in m.groups()[:2])
    return w, h


def classify(title, desc):
    """Retourne (type, sous-type). Types : D duo, T trio, Q pack commode+plan, L lit, B berceau/couffin,
    C commode, A armoire, P plan à poser, M meuble à langer compact, R tiroir, K kit, S matelas/sommier,
    X petit mobilier, N matelas à langer, None sinon."""
    t = re.sub(r"\s+", " ", title.lower())
    ta = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()  # sans accents (titres en capitales)
    tt = t + " " + (desc or "").lower()[:400]
    if re.search(r"housse", t):
        return None, ""
    if re.search(r"matelas a langer", ta):
        return "N", ""
    if re.match(r"chambre bebe", ta) and not re.search(r"lit chambre|chambre transformable", t):
        porte = bool(re.search(r"armoire", t)) and not re.search(r"étagère|etagere|ouverte", t)
        return ("T" if porte else "D"), lit_sub(t, tt)
    if re.match(r"(pack )?(duo|trio)\b|chambre bébé (duo|trio)|^(duo|trio) ", t) or re.search(r"\b(duo|trio)\b.*\+", t):
        comb = bool(re.search(LIT_COMBINE, t))
        porte = bool(re.search(r"armoire", t)) and not re.search(r"étagère|etagere|ouverte", t)
        # « Trio … commode + commode » (3172) : le titre oublie l'armoire, la description la cite
        if re.match(r"(pack )?trio\b", t) and "armoire" not in t and "armoire" in (desc or "").lower():
            porte = True
        sub = lit_sub(t, tt) if not comb else "cb"
        if porte:
            return "T", sub
        return "D", sub
    if re.match(r"pack", t):
        # « Pack chambre bébé complète lit …, commode et armoire », « Pack lit … et combiné commode à langer »
        if re.search(r"\blits?\b", t) and re.search(r"commode|armoire|langer|combin", ta):
            porte = bool(re.search(r"armoire", t)) and not re.search(r"étagère|etagere|ouverte", t)
            return ("T" if porte else "D"), lit_sub(t, tt)
        if re.search(r"\blits?\b", t):
            return None, ""  # « Pack lit + matelas » : le lit est vendu seul aussi
        if re.search(r"commode", t) and re.search(r"langer", t):
            return "Q", ""
        if re.search(r"berceau", t):
            return "B", "ber"
        return None, ""
    if re.match(r"(option )?tiroir", t):
        return "R", lit_sub(t, tt)
    if re.search(r"\bkit\b", t):
        if re.search(r"roulette", t):
            return None, ""  # kit de roulettes : accessoire, pas un kit d'évolution
        return "K", ""
    if re.search(r"sommier|matelas", t):
        return "S", ""
    if re.match(r"(grand )?(plan|dispositif|dipositif) a langer", ta):
        return "P", ""
    if re.search(r"meuble a langer|table a langer", ta):
        return "M", ""
    if re.search(r"support|protection", t):
        return None, ""
    if re.search(r"berceau|cododo", t):
        return "B", "ber"
    if re.search(r"couffin", t):
        return "B", "cou"
    if re.search(r"biblioth", t):
        return "X", "bib"
    if re.search(r"\blits?\b", t) and re.search(LIT_COMBINE, t):
        return "L", "cb"
    if re.search(r"armoire|penderie", t):
        return "A", ""
    if re.search(r"étagère|etagere", t):
        return "X", "bib"
    if re.search(r"bureau|coiffeuse", t) and not re.search(r"commode", t):
        return "X", "bur"
    if re.search(r"\bparc\b", t):
        return "X", "parc"
    if re.search(r"\blits?\b|little big bed|cadre de lit", t):
        return "L", lit_sub(t, tt)
    if re.search(r"commode", t):
        return "C", ""
    if re.search(r"armoire|penderie", t):
        return "A", ""
    return None, ""


# Lit combiné (lit + commode à langer d'un seul tenant). « Combiné commode à langer » seul est une commode.
LIT_COMBINE = r"\blits? (bébé |bebe )?combin|combiné lit|lit chambre|chambre transformable"


def lit_sub(t, tt):
    if re.search(LIT_COMBINE, t):
        return "cb"
    if re.search(r"100\s?x\s?50|50\s?x\s?100", t):
        return "50"  # lit « gain de place » 100x50
    if re.search(r"au sol|jeune enfant", t) and not re.search(r"lit bébé|lit bebe", t):
        return "sol"
    if re.search(r"montessori", t) and re.search(r"70\s?x\s?140|140\s?x\s?70", t):
        return "70"
    if re.search(r"montessori", t):
        return "sol"
    if re.search(r"cadre de lit|2 places|adulte", t):
        return "gd"
    if re.search(r"70\s?x\s?140|140\s?x\s?70|little big", t):
        return "70"
    if re.search(r"140\s?x\s?(190|200)", t):
        return "gd"
    if re.search(r"60\s?x\s?120|120\s?x\s?60", t):
        if re.search(r"non transformable", t):
            return "60"
        if re.search(r"évolutif|evolutif|transformable|en 90\s?x\s?(190|200)", t):
            return "60t"
        return "60"
    if re.search(r"junior|90\s?x\s?(190|200)|190\s?x\s?90|200\s?x\s?90", t):
        return "jr"
    if re.search(r"évolutif|evolutif", t):
        return "70"
    return ""


# Délai d'un libellé, en jours (0 : expédié sous 72 h au plus) ; inconnu = le plus long
def delai(libelle):
    t = libelle.lower()
    for mot, jours in ((r"mois", 30), (r"semaines?", 7), (r"jours?", 1), (r"(?:h|heures?)\b", 1 / 24)):
        m = re.search(r"(\d+)(?:\s*(?:à|-|ou)\s*(\d+))?\s*" + mot, t)
        if m:
            n = math.ceil(int(m.group(2) or m.group(1)) * jours)
            return 0 if n <= 3 else n
    return 0 if re.match(r"(disponible|en stock)$", t) else 99


# Disponibilité affichée sur les fiches (relevé de fetch_dispo.py) → libellé de la popup et délai en jours
def lire_dispo():
    path = os.path.join(HERE, "input", "dispo.json")
    if not os.path.exists(path):
        print("Disponibilité : input/dispo.json absent, aucune pastille (lancer fetch_dispo.py)", file=sys.stderr)
        return {}, ""
    doc = json.load(open(path, encoding="utf-8"))
    out = {}
    for pid, v in doc["produits"].items():
        if "err" in v:
            continue
        txt = re.sub(r"\s+", " ", v.get("d") or v.get("m") or "").strip(" .")
        txt = re.sub(r"(\d)\s?h\b", "\\1 h", txt)  # 72h → 72 h
        txt = re.sub(r"^Disponible\s*[-–]\s*Expédié", "Disponible, expédié", txt)
        ok = bool(v.get("o")) and (v.get("a") or "available") not in ("unavailable", "disabled")
        out[pid] = {"ok": ok, "libelle": txt, "rang": delai(txt)}
    return out, doc.get("releve", "")


# Produits affichés sur les pages de collection (relevé de fetch_pages.py) : {chemin: ensemble d'ids}
def lire_pages():
    path = os.path.join(HERE, "input", "pages.json")
    if not os.path.exists(path):
        print("Pages de collection : input/pages.json absent (lancer fetch_pages.py)", file=sys.stderr)
        return {}
    return {u: set(ids) for u, ids in json.load(open(path, encoding="utf-8"))["pages"].items()}


# Photo d'une tuile : l'image choisie si elle figure encore sur la fiche, sinon la photo principale du produit.
# Produit retiré du flux : l'image choisie reste en ligne, on la garde et on le signale.
def photo(x, rows):
    r = next((r for r in rows if r["id"] == str(x["produit"])), None)
    if not r:
        print("⚠ tuile « %s » : produit %s absent du flux, image %s gardée (à remplacer dans ambiances.json)" % (x["cle"], x["produit"], x.get("image")), file=sys.stderr)
        return x.get("image") or 0
    if x.get("image") in r["photos"]:
        return x["image"]
    print("⚠ tuile « %s » : image %s absente de la fiche %s, photo principale utilisée" % (x["cle"], x.get("image"), x["produit"]), file=sys.stderr)
    return img_id(r["image_link"])


# Photos d'une tuile (la sienne, puis « suite ») : [image, cadrage, zoom, marge gauche %, bord gauche %, bord droit %],
# sans les zéros de fin. Voir « _lire » dans ambiances.json.
def photos(x, rows):
    out = []
    for s in [x] + x.get("suite", []):
        bords = s.get("bords", [0, 0])
        ligne = [photo(dict(s, cle=x["cle"], produit=s.get("produit", x["produit"])), rows), s.get("cadre", ""), s.get("zoom", 0), s.get("decale", 0), bords[0] % 100, bords[1] % 100]
        while ligne and ligne[-1] in (0, ""):
            ligne.pop()
        out.append(ligne)
    if len(out) > 3:
        sys.exit("ERREUR : tuile « %s » : l'animation prévoit 2 ou 3 photos (« suite » d'ambiances.json : 1 ou 2)" % x["cle"])
    return out


# Grand format de chaque photo, d'après sa taille d'origine (fetch_photos.py). Celui du site (large_default, 800 px) entoure
# de blanc une photo plus petite : elle s'affiche alors par son fichier d'origine, s'il a la même forme. Renvoie
# [photos à afficher par leur fichier d'origine, photos sans grand format] ; toutes les autres ont le format 800 px.
def grandes_photos(ids):
    path = os.path.join(HERE, "input", "photos.json")
    if not os.path.exists(path):
        print("⚠ photos : input/photos.json absent, pas de grand format (lancer fetch_photos.py)", file=sys.stderr)
        return [[], sorted(ids)]
    vu = json.load(open(path, encoding="utf-8"))["photos"]
    origine, sans, inconnues = [], [], []
    for i in sorted(ids):
        if str(i) not in vu:
            inconnues.append(i)
            continue
        w, h, grand = vu[str(i)]
        if max(w, h) >= 800 and grand:
            continue
        (origine if 480 <= max(w, h) < 800 and min(w, h) >= 0.94 * max(w, h) else sans).append(i)
    if inconnues:
        print("⚠ photos : %d sans taille relevée, en format moyen (lancer fetch_photos.py) %s" % (len(inconnues), inconnues[:8]), file=sys.stderr)
    return [origine, sorted(sans + inconnues)]


# Calque « Plan à langer Offert » des photos du site : fiches, dates et couleurs lues dans sa balise GTM (dossier habillage/).
# Renvoie l'ensemble des duos et trios, la liste [début, fin, couleur de fond, fiches, mot exigé dans le nom] (dates en
# millisecondes, heure de Paris, 0 = sans limite ; fiches 0 = les duos et trios) et le texte.
# Sans la balise (génération de nuit sur GitHub) : la copie input/habillage.json, réécrite à chaque construction locale.
HABILLAGE = os.path.join(HERE, "..", "..", "habillage", "tag-gtm-habillage.html")
HABILLAGE_COPIE = os.path.join(HERE, "input", "habillage.json")


def lire_habillage():
    if not os.path.exists(HABILLAGE) and os.path.exists(HABILLAGE_COPIE):
        c = json.load(open(HABILLAGE_COPIE, encoding="utf-8"))
        return set(c["duos"]), c["periodes"], c["texte"]
    duos, entrees, texte = lire_balise_habillage()
    if duos:
        with open(HABILLAGE_COPIE, "w", encoding="utf-8") as f:
            json.dump({"source": "balise GTM habillage", "duos": sorted(duos), "periodes": entrees, "texte": texte}, f, ensure_ascii=False)
    return duos, entrees, texte


def lire_balise_habillage():
    if not os.path.exists(HABILLAGE):
        print("⚠ calque « plan à langer offert » : %s absent, pas de calque dans la popup" % HABILLAGE, file=sys.stderr)
        return set(), [], ""
    src = open(HABILLAGE, encoding="utf-8").read()
    src = src[src.index("<script>"):]
    src = re.sub(r"(?m)(^|[\s,;{\[])//[^\n]*", r"\1", src)
    duos = {int(x) for x in re.findall(r"\d+", re.search(r"var DUOS_TRIOS = \[(.*?)\];", src, re.S).group(1))}
    corps = src[src.index("habillages: ["):src.index("if (window.__spoHabillage)")]
    entrees, texte = [], ""

    def ms(v, fin):
        if not v:
            return 0
        jour = len(v) == 10
        t = datetime.datetime.strptime(v.replace("T", " ") + (" 00:00" if jour else ""), "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Paris"))
        if fin:
            t += datetime.timedelta(days=1) if jour else datetime.timedelta(minutes=1)  # borne incluse
        return int(t.timestamp() * 1000)

    for bloc in re.split(r"\{\s*(?=(?:test: \w+,\s*)?cle: ')", corps)[1:]:
        def champ(nom):
            m = re.search(r"\b%s: (null|'([^']*)')" % nom, bloc)
            if not m:
                sys.exit("ERREUR : calque, champ « %s » introuvable dans la balise habillage" % nom)
            return m.group(2)
        if re.search(r"\btest: true", bloc):
            continue
        fiches = re.search(r"\bfiches: (DUOS_TRIOS|\[(.*?)\])", bloc, re.S)
        fond = re.search(r"\bcouleurs: \{ fond: '([^']+)'", bloc)
        titre = re.search(r"\btitreDoitContenir: \{\s*fr: '([^']+)'", bloc)
        texte = texte or re.search(r"\btexte: \{\s*fr: '([^']+)'", bloc).group(1)
        entrees.append([ms(champ("debut"), False), ms(champ("fin"), True), fond.group(1) if fond else "#000",
                        0 if fiches.group(1) == "DUOS_TRIOS" else [int(x) for x in re.findall(r"\d+", fiches.group(2))],
                        norm_mot(titre.group(1)) if titre else ""])
    if not duos or not entrees:
        sys.exit("ERREUR : calque, balise habillage illisible")
    return duos, entrees, texte


def norm_mot(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def main():
    if "--fetch" in sys.argv:
        print("Téléchargement du flux…", file=sys.stderr)
        for essai in range(3):  # le flux met parfois longtemps à répondre : trois essais
            try:
                req = urllib.request.Request(FEED_URL, headers={"User-Agent": "sauthon-reco-build"})
                raw = urllib.request.urlopen(req, timeout=240).read()
                if b"<item>" not in raw:
                    raise ValueError("flux sans produit")
                break
            except Exception as e:
                print("Flux : essai %d sans réponse (%s)" % (essai + 1, e), file=sys.stderr)
                if essai == 2:
                    sys.exit("ERREUR : flux injoignable, catalogue de la veille gardé")
                time.sleep(60)
        open(os.path.join(HERE, "input", "feed.xml"), "wb").write(raw)
    feed_path = os.path.join(HERE, "input", "feed.xml")
    raw = open(feed_path, "rb").read()
    # depuis le 09/11/2026, le flux commence parfois par des avertissements PHP (« Deprecated: … ») avant le XML
    start = min([i for i in (raw.find(b"<?xml"), raw.find(b"<rss")) if i >= 0] or [0])
    if start > 0:
        print("Flux : %d octets de texte avant le XML retirés" % start, file=sys.stderr)
    root = ET.fromstring(raw[start:])
    feed_date = datetime.date.fromtimestamp(os.path.getmtime(feed_path))
    items = root.findall(".//item")

    def g(it, t):
        e = it.find("g:" + t, NS)
        return (e.text or "").strip() if e is not None else ""

    rows = []
    for it in items:
        r = {k: g(it, k) for k in ["id", "title", "description", "custom_label_0", "custom_label_2",
                                   "custom_label_3", "price", "sale_price", "image_link", "link"]}
        r["photos"] = {img_id(e.text) for e in it.findall("g:image_link", NS) + it.findall("g:additional_image_link", NS)}
        rows.append(r)

    colls = sorted({r["custom_label_3"] for r in rows if r["custom_label_3"]}, key=lambda c: (-len(norm(c)), c))
    for r in rows:
        if not r["custom_label_3"]:
            # collection citée le plus tôt dans le titre (« … Camille … décor vanille » → Camille), puis la plus longue
            nt = norm(r["title"])
            hits = [c for c in colls if len(norm(c)) > 3 and norm(c) in nt]
            hit = min(hits, key=lambda c: (nt.index(norm(c)), -len(norm(c)), c)) if hits else None
            if not hit:
                hit = next((fam for key, fam in TITLE_FAMILY if key in norm(r["title"])), None)
            if hit:
                r["custom_label_3"] = hit

    coloris = json.load(open(os.path.join(HERE, "input", "coloris.json")))["final"]

    dispo, dispo_date = lire_dispo()
    ambiances = json.load(open(os.path.join(HERE, "input", "ambiances.json"), encoding="utf-8"))

    # --- sélection et classement des produits ---------------------------------------------
    # les produits non commandables servent encore aux déductions (plan inclus, kits) ; ils sont retirés à la sortie
    products = []
    for r in rows:
        if r["id"] in EXCLUDE or re.search(r"carte cadeau", r["title"], re.I):
            continue
        title = r["title"]
        is_furn = r["custom_label_0"].startswith("MEUBLE") or re.search(FURN_WORDS, title, re.I)
        if not is_furn:
            continue
        if re.search(TEXTILE_WORDS, title, re.I) and not re.search(r"matelas à langer", title, re.I):
            continue
        typ, sub = classify(title, r["description"])
        if not typ:
            continue
        sale, price = money(r["sale_price"]), money(r["price"])
        if sale <= 0 or sale > 5000:
            continue
        w, h = dims(r["description"])
        d = r["description"].lower()
        flags = 0
        plan_sep = re.search(r"(plan|dispositif) à langer[^.]{0,%d}(non fourni|vendu séparément|en option)" % (90 if typ in ("D", "T") else 40), d)
        plan_in = re.search(r"à langer|dal integre", title, re.I) or re.search(
            r"(plan|dispositif) à langer (\(?amovible\)? ?)?(intégré|inclus|intégral)|avec (un )?dispositif à langer|"
            r"plan à langer amovible\.|joues du dispositif à langer", d)
        if typ == "C" and ((plan_in and not plan_sep) or r["id"] in PLAN_INCLUS):
            flags |= 1
        if typ in ("D", "T") and plan_sep:
            flags |= 8192
        if typ in ("D", "T") and re.search(r"plan à langer[^.]{0,40}(inclus|intégré|fourni)", d) and not re.search(r"(non inclus|vendu séparément|en option)", d):
            flags |= 1
        # pack sans commode (« + meuble à langer ») ; pack Duo dont la photo montre une armoire ; lit tout barreaux
        if typ in ("D", "T") and re.search(r"meuble [àa] langer", title, re.I):
            flags |= 2048
        if typ == "D" and re.search(r"armoire", title, re.I):
            flags |= 4096
        if r["id"] in TOUT_BARREAUX:
            flags |= 16384
        if typ == "C" and re.search(r"bureau", title, re.I):
            flags |= 2
        if typ == "A" and (r["id"] in ARMOIRE_OUVERTE or re.search(r"ouverte", title, re.I)):
            flags |= 4
        if r["custom_label_2"].startswith("OUTLET"):
            flags |= 8
        if re.search(r"montessori|au sol", title, re.I):
            flags |= 16
        if re.search(r"kit (de transformation )?(inclus|fourni)|longpans inclus", d):
            flags |= 32
        if re.search(r"90\s?x\s?(190|200)", d) and re.search(r"évolutif|evolutif|transform", d):
            flags |= 64
        if re.search(r"à monter soi-même|a monter soi-meme|monter soi-même", d):
            flags |= 128
        if re.search(r"\b7\s?ans", d):
            flags |= 256
        if re.search(r"adolescen", d):
            flags |= 512
        products.append({
            "id": r["id"], "title": title, "name": clean_name(title), "type": typ, "sub": sub,
            "coll": r["custom_label_3"], "fam": family_of(r["custom_label_3"]),
            "sale": sale, "price": price, "img": img_id(r["image_link"]), "w": w, "h": h, "flags": flags,
            "desc": d,
        })

    by_id = {p["id"]: p for p in products}

    # --- gammes -----------------------------------------------------------------------------
    fams = sorted({p["fam"] for p in products if p["fam"]})
    gidx = {f: i for i, f in enumerate(fams)}

    # --- coloris : table validée sur photo --------------------------------------------------
    col_list = []
    for c in coloris:
        fam = c["gamme"]
        if fam not in gidx:
            continue
        acc = ACCENT_CODE.get(c.get("couleur_accent") or "", 0)
        sec = c.get("teinte_secondaire") or ""
        sec_code = -1  # ancien codage, gardé pour le rapport
        for k, v in TEINTE_CODE.items():
            if sec.startswith(k):
                sec_code = v
                break
        if sec.startswith("Couleur"):
            sec_code = 4 if not acc else -1
        col_list.append({
            "g": gidx[fam], "fam": fam, "label": c["coloris_commercial"], "ids": set(c["produits_ids"]),
            "flux": c.get("collections_flux") or [],
            "t": TEINTE_CODE.get(c.get("teinte_client") or "", -1), "t2": sec_code, "acc": acc, "k": couleurs_coloris(c),
            "hex": c["hex_approx"], "hero": img_id(c["image_representative"]),
            "style": c.get("style") or [],
        })
    # libellés courts
    for c in col_list:
        lab = re.sub(r"\s*\(.*?\)", "", c["label"]).strip()
        lab = re.sub(r"^(Tokyo|Paloma|Nao) ", "", lab)
        if lab.lower() in ("unique", "paloma"):
            lab = {"PALOMA": "Blanc et chêne"}.get(c["fam"], "")
        c["short"] = lab
    fam_cols = defaultdict(list)
    for i, c in enumerate(col_list):
        fam_cols[c["fam"]].append(i)

    # ambiance(s) de chaque coloris : table validée (ambiances.json), clé « GAMME / coloris »
    amb_rang = {x["cle"]: i for i, x in enumerate(ambiances["ambiances"])}
    fautes = ["%s → %s" % (k, x) for k, v in ambiances["coloris"].items() for x in ([v] if isinstance(v, str) else v or []) if x and x != "autre" and x not in amb_rang]
    if fautes:
        sys.exit("ERREUR : ambiance inconnue dans ambiances.json (attendu : %s, autre) : %s" % (", ".join(amb_rang), " ; ".join(fautes)))
    amb_vues = set()
    for c in col_list:
        cle = c["fam"] + " / " + c["short"]
        val = ambiances["coloris"].get(cle)
        amb_vues.add(cle)
        c["amb"] = None if val is None else [amb_rang[x] for x in ([val] if isinstance(val, str) else val) if x and x != "autre"]
    inconnues = sorted(set(ambiances["coloris"]) - amb_vues)

    # rattachement produit → coloris
    tokens = {
        "Caramel": ["caramel"], "Sauge": ["sauge"], "Terracotta": ["terracotta"], "Gris Volcan": ["gris volcan"],
        "Blanc Lin": ["blanc lin"], "Argile Douce": ["argile"], "Bleu nuit": ["bleu nuit"], "Corail": ["corail"],
        "Tokyo Blanc": ["blanche", "blanc"], "Tokyo Terracotta": ["terracotta"], "Tokyo Sauge": ["sauge"],
        "Bois Blanc": ["bois blanc", "blanc et bois"], "Blanc": ["blanc"], "Bois": ["bois"], "Vanille": ["vanille"],
        "Chêne sépia": ["sépia", "sepia"], "Blanc (bouton boule blanc)": ["boule"], "Rose (boutons cœur)": ["coeur", "cœur"],
        "Gris (boutons étoile)": ["étoile", "etoile"], "Blanc Bois": ["blanc bois"], "Vernis naturel": ["vernis"],
        "Chêne Doré": ["doré", "dore"], "Chêne Silex": ["silex"], "Hêtre cendré": ["cendré", "cendre"],
        "Paloma Bois": ["paloma bois"],
    }

    def token_hits(p, idxs):
        tl = p["title"].lower()
        hits = []
        for i in idxs:
            for tok in tokens.get(col_list[i]["label"], []):
                if tok in tl:
                    hits.append((len(tok), i))
        return hits

    direct_types = defaultdict(set)  # (fam, type, sub) -> coloris qui ont ce produit en propre
    for p in products:
        for i in fam_cols.get(p["fam"], []):
            if p["id"] in col_list[i]["ids"]:
                direct_types[(p["fam"], p["type"], p["sub"])].add(i)
    unassigned = Counter()
    for p in products:
        p["c"] = -1
        idxs = fam_cols.get(p["fam"], [])
        if not idxs:
            continue
        direct = [i for i in idxs if p["id"] in col_list[i]["ids"]]
        hits = token_hits(p, idxs)
        if direct:
            # listé dans plusieurs coloris (ex. lit Tokyo, identique pour les 3 portes) : commun
            p["c"] = -1 if len(direct) > 1 else direct[0]
            continue
        if len(idxs) == 1:
            p["c"] = idxs[0]
            continue
        by_flux = [i for i in idxs if p["coll"] in col_list[i]["flux"] and sum(p["coll"] in col_list[j]["flux"] for j in idxs) == 1]
        if by_flux:
            p["c"] = by_flux[0]
            continue
        if hits:
            p["c"] = max(hits)[1]
        else:
            unassigned[p["fam"]] += 1  # commun à tous les coloris de la gamme

    # packs : plan inclus si la commode de la gamme l'intègre ; Trio seulement avec une armoire à portes
    for p in products:
        if p["type"] not in ("D", "T") or not p["fam"]:
            continue
        same = [q for q in products if q["fam"] == p["fam"] and q["type"] == "C" and (q["c"] == p["c"] or q["c"] == -1 or p["c"] == -1)]
        if same and all(q["flags"] & 1 for q in same):
            p["flags"] |= 1
        arm = [q for q in products if q["fam"] == p["fam"] and q["type"] == "A"]
        if p["type"] == "T" and arm and all(q["flags"] & 4 for q in arm):
            p["type"] = "D"
            p["flags"] |= 4096

    # plans compatibles et kits
    fam_items = defaultdict(list)
    for p in products:
        if p["fam"]:
            fam_items[p["fam"]].append(p)
    for p in products:
        p["kit"] = 0
        if p["type"] == "L" and p["sub"] == "70" and not (p["flags"] & 32):
            kits = [k for k in fam_items.get(p["fam"], []) if k["type"] == "K" and re.search(r"\blit\b|140", k["title"], re.I)]
            if kits and re.search(r"kit[^.]{0,40}(non inclus|vendu séparément|en option)|option", p["desc"]):
                p["kit"] = int(min(kits, key=lambda k: k["sale"])["id"])
        if p["id"] in KIT_LIT and KIT_LIT[p["id"]] in by_id:
            p["kit"] = int(KIT_LIT[p["id"]])

    # produits non commandables : retirés des suggestions (et des kits)
    indispo = [(p["id"], p["title"]) for p in products if p["id"] in dispo and not dispo[p["id"]]["ok"]]
    hors = {i for i, _ in indispo}
    products = [p for p in products if p["id"] not in hors]
    for p in products:
        if str(p["kit"]) in hors:
            p["kit"] = 0
    by_id = {p["id"]: p for p in products}

    # pages de collection : celle du coloris, sinon celle de la gamme ; drapeau 1024 = produit affiché sur sa page
    pages = lire_pages()

    def page_de(fam, i=None):
        u = COLORIS_URL.get(fam + " / " + col_list[i]["short"]) if i is not None else None
        return chemin(u or COLLECTION_URL.get(fam, ""))

    for p in products:
        if not p["fam"]:
            continue
        urls = {page_de(p["fam"], p["c"])} if p["c"] >= 0 else {page_de(p["fam"], i) for i in fam_cols.get(p["fam"], [])} | {page_de(p["fam"])}
        if any(int(p["id"]) in pages.get(u, ()) for u in urls if u):
            p["flags"] |= 1024
    # une page qui ne montre aucun meuble du coloris n'est pas proposée (« - »)
    for i, c in enumerate(col_list):
        u = page_de(c["fam"], i)
        meubles = [p for p in products if p["fam"] == c["fam"] and p["c"] in (i, -1) and p["type"] in "LCADTQB"]
        vus = sum(1 for p in meubles if p["flags"] & 1024)
        propres = sum(1 for p in meubles if p["flags"] & 1024 and p["c"] == i)
        c["page"] = "" if not u else (u if propres and (c["fam"] + " / " + c["short"]) in COLORIS_URL else ("" if propres else "-"))
        c["pagevus"] = (vus, propres, len(meubles))

    # --- sortie compacte -------------------------------------------------------------------
    G = []
    for f in fams:
        styles = set()
        for i in fam_cols.get(f, []):
            for s in col_list[i]["style"]:
                s = s.lower()
                if "rétro" in s or "vintage" in s or "70" in s:
                    styles.add("r")
                if "bohème" in s or "boheme" in s:
                    styles.add("b")
                if "scandinave" in s:
                    styles.add("s")
        txt = " ".join(p["desc"] for p in fam_items.get(f, []))
        if re.search(r"\b(rétro|retro|vintage|sixties|seventies|mid-century)\b", txt):
            styles.add("r")
        if re.search(r"\bscandinave\b", txt):
            styles.add("s")
        slug = COLLECTION_URL.get(f)
        if slug and pages and not any(p["fam"] == f and p["flags"] & 1024 for p in products):
            slug = ""
        G.append([
            LABELS.get(f, f.title()), slug or "", 1 if f in BABYPRICE else 0, SISTERS.get(f, 0),
            1 if f in BOIS_CHAUD else 0, "".join(sorted(styles)),
        ])
    C = [[c["g"], c["short"], c["t"], c["t2"], c["acc"], c["hex"], c["hero"], " ".join(c["k"]),
          "".join(str(x) for x in (c["amb"] or []))] + ([c["page"]] if c["page"] else []) for c in col_list]

    def sans_accent(x):  # même longueur que le texte d'origine
        return "".join(unicodedata.normalize("NFD", ch)[0] for ch in unicodedata.normalize("NFC", x))

    def short_name(p):
        n = unicodedata.normalize("NFC", p["name"])
        # « tête de lit forme Arche » : ici Arche est une forme, pas la collection
        n = re.sub(r"\bforme arche\b", "en forme d’\x00", n, flags=re.I)
        for lab in sorted({p["coll"] or "", LABELS.get(p["fam"] or "", ""), (p["fam"] or "").title()}, key=len, reverse=True):
            if len(lab) < 3:
                continue
            pat = re.compile(r"[\s\-–,]*\b" + re.escape(sans_accent(lab)) + r"\b[\s\-–,]*", re.I)
            m = pat.search(sans_accent(n))
            if m:
                n = (n[:m.start()] + " " + n[m.end():]).strip(" -–,")
        n = re.sub(r"\s{2,}", " ", n).strip().replace("\x00", "arche")
        return n if len(n) >= 4 else p["name"]

    # matelas à langer : seuls ceux du carrousel « 68x52 compatibles » sont utiles
    def keep(p):
        if p["type"] != "N":
            return True
        return not re.search(r"voyage|grand mod|68x84|84x68|housse", p["name"], re.I) and p["id"] not in MATELAS_LANGER_EXCLUS

    # libellés de disponibilité, du plus rapide au plus long : [libellé, rang] (index 0 = inconnue)
    libelles = sorted({(v["rang"], v["libelle"]) for v in dispo.values() if v["ok"] and v["libelle"]})
    DI = [["", 0]] + [[lab, rg] for rg, lab in libelles]

    def dispo_index(v):
        return DI.index([v["libelle"], v["rang"]]) if v and v["ok"] and v["libelle"] else 0

    # calque « plan à langer offert » : drapeau 32768 sur les duos et trios de l'offre
    calque_ids, calque, calque_txt = lire_habillage()
    for p in products:
        if int(p["id"]) in calque_ids:
            p["flags"] |= 32768
    P = []
    for p in sorted(filter(keep, products), key=lambda x: int(x["id"])):
        P.append([
            int(p["id"]), short_name(p), p["type"], p["sub"], gidx.get(p["fam"], -1), p["c"],
            p["sale"], p["price"] if p["price"] > p["sale"] + 0.005 else 0, p["img"], p["w"], p["h"], p["flags"], p["kit"],
            dispo_index(dispo.get(p["id"])),
        ])
    data = {
        "v": feed_date.strftime("%d/%m/%Y"),
        "dv": dispo_date.split(" ")[0] if dispo else "",  # date du relevé de disponibilité
        "g": G, "c": C, "p": P,
        "mat": {k: int(v) for k, v in MATELAS_LIT.items() if v in by_id},
        "lin": {str(k): int(v) for k, v in LINGE_ACCENT.items()},
        "mlx": sorted(int(x) for x in MATELAS_LANGER_EXCLUS),
        "di": DI,  # disponibilités : [libellé affiché, délai en jours]
        # tuiles : [clé, libellé, photos] ; types de lit : [photos, produit], puis les mêmes par ambiance
        "am": [[x["cle"], x["libelle"], photos(x, rows)] for x in ambiances["ambiances"]],
        "lk": {x["cle"]: [photos(x, rows), int(x["produit"])] for x in ambiances["lits"]},
        "la": {a: {x["cle"]: [photos(x, rows), int(x["produit"])] for x in l} for a, l in ambiances["lits_ambiance"].items()},
        # calque « plan à langer offert » du site : [début, fin, fond, fiches ou 0 = drapeau 32768, mot du nom], texte
        "hb": calque, "ht": calque_txt,
    }
    # linge : ces produits sont textiles, on les ajoute à part
    extra = []
    for r in rows:
        if r["id"] in LINGE_ACCENT.values():
            pr, sp = money(r["price"]), money(r["sale_price"])
            extra.append([int(r["id"]), clean_name(r["title"]), "Z", "", -1, -1, sp, pr if pr > sp + 0.005 else 0,
                          img_id(r["image_link"]), 0, 0, 0, 0, 0])
    data["p"].extend(extra)
    tuiles = [x[2] for x in data["am"]] + [x[0] for x in data["lk"].values()] + [x[0] for l in data["la"].values() for x in l.values()]
    data["ph"] = grandes_photos({i for i in [p[8] for p in data["p"]] + [c[6] for c in C] + [t[0] for l in tuiles for t in l] if i})
    # clés de gamme (ordre de data.json) : utiles pour compléter input/coloris.json
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    json.dump(fams, open(os.path.join(HERE, "out", "gammes.json"), "w", encoding="utf-8"), ensure_ascii=False)
    out = os.path.join(HERE, "..", "dist", "data.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

    # --- rapport ----------------------------------------------------------------------------
    print("Produits retenus :", len(P), "| gammes :", len(G), "| coloris :", len(C))
    print("Par type :", dict(Counter(p["type"] for p in products)))
    print("Lits par sous-type :", dict(Counter(p["sub"] for p in products if p["type"] == "L")))
    print("Packs D/T par lit :", dict(Counter((p["type"], p["sub"]) for p in products if p["type"] in "DT")))
    print("Commodes avec plan :", sum(1 for p in products if p["type"] == "C" and p["flags"] & 1), "/", sum(1 for p in products if p["type"] == "C"))
    print("Lits avec kit :", sum(1 for p in products if p["kit"]))
    print("Produits sans coloris dans une gamme multi-coloris (communs) :", dict(unassigned))
    print("Sans largeur (C/A) :", [p["id"] for p in products if p["type"] in "CA" and not p["w"]][:20])
    print("Photos : %d par leur fichier d'origine, %d sans grand format, les autres en 800 px" % tuple(len(x) for x in data["ph"]))
    print("Taille JSON :", os.path.getsize(out), "octets")
    print("Délais :", DI[1:])
    sans = [p["id"] for p in products if keep(p) and p["id"] not in dispo]
    print("Disponibilité relevée le", dispo_date or "—", ":", dict(Counter(dispo[p["id"]]["libelle"] for p in products if keep(p) and p["id"] in dispo)),
          "| sans relevé :", len(sans), sans[:8], "| non commandables, retirés :", indispo)
    print("Calque « %s » : %d duos et trios, périodes : %s" % (calque_txt, sum(1 for p in products if p["flags"] & 32768), [
        (datetime.datetime.fromtimestamp(x[0] / 1000, ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y %H:%M") if x[0] else "—",
         datetime.datetime.fromtimestamp(x[1] / 1000, ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y %H:%M") if x[1] else "—", x[2], x[3] or "duos et trios", x[4]) for x in calque]))
    avec_meubles = {p["fam"] for p in products if p["type"] in "LBCADTQM"}
    muets = [c["fam"] + " / " + c["short"] for c in col_list if c["amb"] is None and c["fam"] in avec_meubles]
    print("Ambiances :", {x["cle"]: sum(1 for c in col_list if i in (c["amb"] or [])) for i, x in enumerate(ambiances["ambiances"])},
          "| coloris à classer :", muets, "| clés inconnues :", inconnues)
    print("Pages de collection (meubles affichés, dont propres au coloris, sur total) :",
          {c["fam"] + " / " + c["short"]: "%d, %d / %d%s" % (c["pagevus"] + (" " + c["page"],)) for c in col_list if page_de(c["fam"], col_list.index(c)) and c["pagevus"][2]})
    bad = [(p["id"], p["title"]) for p in products if p["type"] == "P" and (p["sale"] > 200 or re.search(r"chambre", p["title"], re.I))]
    if bad:
        sys.exit("ERREUR : produits classés « plan à langer » suspects : %s" % bad)
    bad = [(p["id"], p["title"]) for p in products if p["type"] == "L" and p["sub"] == "sol" and p["kit"]]
    if bad:
        sys.exit("ERREUR : kit attribué à un lit au sol : %s" % bad)


if __name__ == "__main__":
    main()

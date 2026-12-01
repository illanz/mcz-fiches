"""Test hors ligne de la version traduite : traduction, replis, et français inchangé.

Vérifie qu'une fiche traduite se publie en anglais, qu'un passage sans traduction reste en
français et est signalé, et que la page française n'est pas modifiée au passage.
"""
import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PIL import Image  # noqa: E402

import build  # noqa: E402
import test_offline as ech  # noqa: E402
from mcz import i18n, render  # noqa: E402
from mcz.media import Media  # noqa: E402

# Quelques passages de la fiche d'exemple. Volontairement incomplet : « Fiche technique » n'y est
# pas (libellé de repli attendu) et « Section inconnue… » non plus (français attendu).
PAIRES = [
    {"fr": "ATELIER FRESQUE", "en": "MURAL PAINTING WORKSHOP"},
    {"fr": "Découvrez le “Pop Art” et mettez vos valeurs en images",
     "en": "Discover “Pop Art” and turn your values into a painting"},
    {"fr": "Déroulé", "en": "How it works"},
    {"fr": "Options disponibles", "en": "Available options"},
    {"fr": "Fresque sur-mesure avec un visuel travaillé en amont",
     "en": "Custom mural, with the artwork prepared in advance"},
    # mise en forme différente du texte publié : la correspondance doit tout de même se faire
    {"fr": "Voir <em>Pop Art (Keith Haring)</em>, Street Art. Deuxième ligne",
     "en": "See <strong>Pop Art (Keith Haring)</strong>, Street Art.<br>Second line"},
    # apostrophe droite alors que la fiche publie une apostrophe courbe
    {"fr": "Lien vers la page de l'animation sur le site www.madcityzen.fr",
     "en": "See this activity on www.madcityzen.fr"},
    {"fr": "Durée", "en": "Duration"},
    {"fr": "Jusqu’a 800 pax", "en": "Up to 800 pax"},
    {"fr": "Tarifs spécifiques", "en": "Specific pricing"},
    {"fr": "Un passage qui n’existe plus dans la fiche", "en": "A segment that no longer exists"},
]

ko = []


def check(nom, condition, detail=""):
    print(("  ok   " if condition else "  ÉCHEC ") + nom + ("" if condition else f"  -> {detail}"))
    if not condition:
        ko.append(nom)


def fiche_exemple(tmp):
    media = Media(tmp / "cache", tmp / "out", lambda *a: None)
    sample = tmp / "s.jpg"
    Image.new("RGB", (1200, 800), (243, 173, 34)).save(sample)
    media._download = lambda url: sample.read_bytes()
    media.vimeo_meta = {"https://vimeo.com/89089396": {"thumbnail_url": "x", "duration": 75},
                        "https://vimeo.com/52937485/92864f55d2": {"thumbnail_url": None, "duration": None}}
    n = ech.FakeNotion()
    state = {"fiches": {}}
    cfg = {"id": "p1", "slug": "atelier-fresque", "photo_tags": ["T"], "category": "Artistique"}
    return build.build_fiche(n, media, build.PhotoLibrary(n, media, state), state, cfg, "p1", "Artistique")


def main():
    tmp = Path(tempfile.mkdtemp())
    f = fiche_exemple(tmp)

    # --- extraction des passages
    segs = i18n.segments(f)
    check("le titre ouvre la liste des passages", segs[0] == "ATELIER FRESQUE", segs[:1])
    check("aucun passage vide", all(s.strip() for s in segs))
    check("aucun doublon", len(segs) == len(set(segs)), len(segs) - len(set(segs)))
    check("le tableau est inclus", "Jusqu’a 800 pax" in segs)
    check("le lien vers le site est inclus",
          any("Lien vers la page" in s for s in segs))

    # --- traduction
    dico = i18n.Dico(PAIRES, "en")
    fe = i18n.traduire(f, dico, "en")
    html_en = render.page(fe, "media/logo.svg", "/en/pdf/atelier-fresque.pdf", "media/fftb.png",
                          lang="en", alt="/atelier-fresque")
    html_fr = render.page(f, "media/logo.svg", "/pdf/atelier-fresque.pdf", "media/fftb.png",
                          alt="/en/atelier-fresque")

    check("la page anglaise est en anglais", '<html lang="en">' in html_en)
    check("habillage traduit", "Technical sheet" in html_en and "Updated" in html_en
          and "Download the PDF sheet" in html_en, "habillage")
    check("date au format anglais", "24 July 2026" in html_en, i18n.date(f["updated"], "en"))
    check("titre traduit", "Mural Painting Workshop" in html_en)
    check("accroche traduite", "turn your values into a painting" in html_en)
    check("section traduite", "How it works" in html_en)
    check("correspondance malgré une mise en forme différente", "Second line" in html_en)
    check("correspondance malgré une apostrophe de forme différente",
          "See this activity on www.madcityzen.fr" in html_en)
    check("cellule de tableau traduite", "Up to 800 pax" in html_en and "Duration" in html_en)
    check("section libre traduite", "Specific pricing" in html_en)

    # --- replis
    check("libellé de repli pour une section standard non traduite",
          "Technical details" in html_en and "Fiche technique" not in html_en)
    check("passage non traduit publié en français",
          "Section inconnue conservée telle quelle" in html_en)
    check("passage non traduit signalé",
          "Section inconnue conservée telle quelle" in dico.manquants, dico.manquants)
    check("le repli de section ne compte pas comme un manque",
          "Fiche technique" not in dico.manquants, dico.manquants)
    check("traduction périmée signalée",
          dico.orphelins == ["Un passage qui n’existe plus dans la fiche"], dico.orphelins)

    # --- le français n'est pas touché
    check("la fiche française n'est pas modifiée par la traduction",
          f["title"] == "ATELIER FRESQUE" and "Déroulé" in [s["title"] for s in f["sections"]])
    check("la page française reste française",
          '<html lang="fr">' in html_fr and "Fiche technique" in html_fr
          and "Technical details" not in html_fr)

    # --- sélecteur de langue
    check("sélecteur sur la page française",
          'class="lang"' in html_fr and 'href="/en/atelier-fresque"' in html_fr
          and 'hreflang="en"' in html_fr)
    check("sélecteur sur la page anglaise",
          'class="lang"' in html_en and 'href="/atelier-fresque"' in html_en
          and 'hreflang="fr"' in html_en)
    check("la langue courante n'est pas un lien",
          '<span class="on" aria-current="true">' in html_fr
          and html_fr.count('class="lang"') == 1)
    check("le globe est dessiné dans le style du site",
          '<circle cx="12" cy="12" r="9"/>' in html_fr and 'stroke-width="2"' in html_fr)
    check("aucun drapeau (ni SVG, ni émoji)",
          "#002654" not in html_fr and "\U0001f1eb\U0001f1f7" not in html_fr
          and "\U0001f1ec\U0001f1e7" not in html_fr)
    check("aucun sélecteur sans traduction",
          'class="lang"' not in render.page(f, "media/logo.svg"))

    # --- accueil anglais
    idx = render.index([fe], "media/logo.svg", build.BASE_URL, lang="en", alt="/")
    check("accueil anglais", "Activity technical sheets" in idx and '<html lang="en">' in idx)
    check("l'accueil anglais pointe vers les fiches anglaises", 'href="/en/atelier-fresque"' in idx)

    # --- glossaire commun
    gloss = {i18n.cle("Section inconnue conservée telle quelle"): "Boilerplate from the glossary",
             i18n.cle("Déroulé"): "GLOSSAIRE", i18n.cle("Photos"): "Photos"}
    d2 = i18n.Dico(PAIRES, "en", gloss)
    f2 = i18n.traduire(f, d2, "en")
    html2 = render.page(f2, "media/logo.svg", lang="en")
    check("le glossaire traduit un passage absent du fichier de la fiche",
          "Boilerplate from the glossary" in html2)
    check("le fichier de la fiche l'emporte sur le glossaire",
          "How it works" in html2 and "GLOSSAIRE" not in html2)
    check("un passage du glossaire n'est pas compté comme manquant",
          "Section inconnue conservée telle quelle" not in d2.manquants, d2.manquants)
    # une traduction identique au français ne doit pas être prise pour une absence de traduction
    f3 = copy.deepcopy(f)
    f3["media_title"] = "Photos"
    t3 = i18n.traduire(f3, i18n.Dico([], "en", gloss), "en")
    check("une section « Photos » reste « Photos » et ne devient pas « Photos & Videos »",
          t3["media_title"] == "Photos", t3["media_title"])

    # --- écriture des passages à traduire
    faux = Path(tempfile.mkdtemp())
    (faux / "config" / "en").mkdir(parents=True)
    cible = faux / "config" / "en" / "atelier-fresque.json"
    cible.write_text(json.dumps({"slug": "atelier-fresque", "segments": PAIRES}, ensure_ascii=False), encoding="utf-8")
    vrai_root, build.ROOT = build.ROOT, faux
    try:
        build.ecrire_segments([f], "en")
    finally:
        build.ROOT = vrai_root
    ecrit = json.loads(cible.read_text(encoding="utf-8"))["segments"]
    par_fr = {s["fr"]: s["en"] for s in ecrit}
    check("tous les passages de la fiche sont listés", len(ecrit) == len(segs), f"{len(ecrit)} / {len(segs)}")
    check("les traductions saisies sont conservées", par_fr.get("ATELIER FRESQUE") == "MURAL PAINTING WORKSHOP")
    check("les passages non traduits sont vides",
          par_fr.get("Section inconnue conservée telle quelle") == "")
    check("les traductions périmées sortent du fichier",
          "Un passage qui n’existe plus dans la fiche" not in par_fr)

    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(faux, ignore_errors=True)
    print()
    if ko:
        print(f"{len(ko)} VÉRIFICATION(S) EN ÉCHEC : {ko}")
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()

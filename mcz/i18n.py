"""Langues du site : textes de l'habillage, et traduction du contenu des fiches.

Le contenu des fiches vient de Notion, en français. Sa traduction vit dans
`config/<langue>/<slug>.json` : une liste de paires {"fr": …, "en": …}, relue et corrigée
à la main, qu'aucun automatisme ne réécrit.

La correspondance se fait sur le texte français **normalisé** (balises, entités HTML et
espaces ignorés, casse indifférente) : retoucher un gras ou une espace dans Notion ne fait
donc pas perdre la traduction. En revanche, si le texte français change vraiment, le passage
n'a plus de traduction : il est alors publié **en français** et signalé dans le rapport de
publication, plutôt que de laisser passer en silence une version anglaise périmée.
"""
import copy
import html
import json
import re
from datetime import datetime

LANGS = ("fr", "en")

MOIS_EN = ("January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December")

UI = {
    "fr": {
        "code": "fr",
        "autre": "en",
        "nom_autre": "English",
        "aria_autre": "Read this sheet in English",
        "kicker": "Fiche technique",
        "maj": "Mise à jour le",
        "titre_suffixe": "Fiche technique MadCityZen",
        "pdf_nom": "Fiche-technique-MadCityZen",
        "pdf_telecharger": "Télécharger la fiche PDF",
        "pdf_imprimer": "Imprimer",
        "fftb_alt": "Fédération Française de Team Building",
        "fftb_texte": "Membre de la<br>Fédération Française<br>de Team Building",
        "fftb_pdf": "Membre de la<br>Fédération Française<br>de Team Building",
        "video": "Vidéo",
        "video_lire": "Lire la vidéo (nouvel onglet)",
        "video_miniature": "Miniature de la vidéo",
        "video_lien": "▶ Voir la vidéo",
        "photo_une": "{n} photo",
        "photo_plusieurs": "{n} photos",
        "video_une": "{n} vidéo",
        "video_plusieurs": "{n} vidéos",
        "photo_agrandir": "Agrandir la photo {n}",
        "photo_alt": "{titre}, photo {n}",
        "photo_agrandie": "Photo agrandie",
        "fermer": "Fermer",
        "media_defaut": "Photos & Vidéos",
        "media_photos": "Photos",
        "accueil_titre": "Fiches techniques MadCityZen",
        "accueil_kicker": "Fiches techniques",
        "accueil_h1": "Fiches techniques des animations",
        "accueil_intro": ("Nos {n} animations classées par univers. Cliquez sur une fiche pour consulter "
                          "le détail technique, le staff, les besoins sur place, les photos et les vidéos."),
        "accueil_categories": "Catégories",
        "accueil_chercher": "Rechercher…",
        "accueil_chercher_aria": "Rechercher une animation",
        "accueil_resultats": "Résultats",
        "accueil_rien": "Aucune animation ne correspond à cette recherche.",
        "fiche_une": "fiche",
        "fiche_plusieurs": "fiches",
        "pied": "MadCityZen · Animations et team building",
        "pdf_deroule": "Déroulé (résumé)",
        "pdf_deroule_suite": "Déroulé complet sur la fiche en ligne.",
        "pdf_en_ligne": "Fiche complète en ligne",
        "pdf_a_voir": "à voir en ligne",
        "sections": {},
    },
    "en": {
        "code": "en",
        "autre": "fr",
        "nom_autre": "Français",
        "aria_autre": "Lire cette fiche en français",
        "kicker": "Technical sheet",
        "maj": "Updated",
        "titre_suffixe": "MadCityZen technical sheet",
        "pdf_nom": "MadCityZen-technical-sheet",
        "pdf_telecharger": "Download the PDF sheet",
        "pdf_imprimer": "Print",
        "fftb_alt": "French Team Building Federation",
        "fftb_texte": "Member of the<br>Fédération Française<br>de Team Building",
        "fftb_pdf": "Member of the<br>Fédération Française<br>de Team Building",
        "video": "Video",
        "video_lire": "Play the video (new tab)",
        "video_miniature": "Video thumbnail",
        "video_lien": "▶ Watch the video",
        "photo_une": "{n} photo",
        "photo_plusieurs": "{n} photos",
        "video_une": "{n} video",
        "video_plusieurs": "{n} videos",
        "photo_agrandir": "Enlarge photo {n}",
        "photo_alt": "{titre}, photo {n}",
        "photo_agrandie": "Enlarged photo",
        "fermer": "Close",
        "media_defaut": "Photos & Videos",
        "media_photos": "Photos",
        "accueil_titre": "MadCityZen technical sheets",
        "accueil_kicker": "Technical sheets",
        "accueil_h1": "Activity technical sheets",
        "accueil_intro": ("Our {n} activities, by theme. Open a sheet for the technical details, the staff, "
                          "what is needed on site, the photos and the videos."),
        "accueil_categories": "Categories",
        "accueil_chercher": "Search…",
        "accueil_chercher_aria": "Search for an activity",
        "accueil_resultats": "Results",
        "accueil_rien": "No activity matches this search.",
        "fiche_une": "sheet",
        "fiche_plusieurs": "sheets",
        "pied": "MadCityZen · Events and team building",
        "pdf_deroule": "How it works (summary)",
        "pdf_deroule_suite": "Full description on the online sheet.",
        "pdf_en_ligne": "Full sheet online",
        "pdf_a_voir": "to see online",
        # Libellés de repli des sections connues : utilisés quand le titre venu de Notion
        # n'a pas de traduction propre dans le fichier de la fiche.
        "sections": {
            "deroule": "How it works",
            "options": "Available options",
            "technique": "Technical details",
            "staff": "Staff",
            "client": "The client provides",
            "media": "Photos & Videos",
        },
    },
}


def t(lang, cle, **kw):
    """Texte d'habillage. Les clés manquantes retombent sur le français."""
    val = UI.get(lang, UI["fr"]).get(cle, UI["fr"].get(cle, ""))
    return val.format(**kw) if kw and isinstance(val, str) else val


def nombre(lang, cle_une, cle_plusieurs, n):
    return t(lang, cle_une if n <= 1 else cle_plusieurs, n=n)


def date(iso, lang="fr"):
    try:
        d = datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
    except Exception:
        return ""
    if lang == "en":
        return f"{d.day} {MOIS_EN[d.month - 1]} {d.year}"
    return d.strftime("%d/%m/%Y")


# Notion mélange apostrophes droites et courbes, guillemets français et anglais, tirets de
# longueurs diverses : ces variantes ne doivent pas faire perdre une traduction.
EQUIVALENTS = str.maketrans({
    "’": "'", "‘": "'", "ʼ": "'", "´": "'",
    "“": '"', "”": '"', "«": '"', "»": '"',
    "–": "-", "—": "-", "−": "-", "…": "...",
})


def cle(s):
    """Clé de correspondance d'un passage : son texte visible, sans mise en forme."""
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s).translate(EQUIVALENTS)
    return re.sub(r"\s+", " ", s).strip().casefold()


def glossaire(chemin, lang="en"):
    """Traductions communes à toutes les fiches : {clé : traduction}.

    Le texte d'ossature (en-têtes de tableau, « Temps de montage », « Le client doit fournir »…)
    revient à l'identique sur des dizaines de fiches. Le ranger une fois ici évite de le répéter
    dans chaque fichier, et une correction de formulation ne se fait qu'à un seul endroit."""
    if not chemin.exists():
        return {}
    doc = json.loads(chemin.read_text(encoding="utf-8"))
    return {cle(p["fr"]): p[lang] for p in doc.get("segments", []) if p.get("fr") and p.get(lang)}


class Dico:
    """Traductions d'une fiche : son propre fichier d'abord, le glossaire commun ensuite."""

    def __init__(self, paires=(), lang="en", commun=None):
        self.lang = lang
        self.par_cle = {}
        self.ordre = []
        self.commun = commun or {}
        for p in paires:
            fr, en = p.get("fr", ""), p.get(lang, "")
            self.ordre.append(p)
            if fr and en:
                self.par_cle[cle(fr)] = en
        self.manquants = []     # passages sans traduction, dans l'ordre de la fiche
        self.utilises = set()

    @classmethod
    def charger(cls, chemin, lang="en", commun=None):
        doc = json.loads(chemin.read_text(encoding="utf-8"))
        return cls(doc.get("segments", []), lang, commun)

    def connu(self, fr):
        """Le passage a-t-il une traduction ? À ne pas deviner en comparant les textes : une
        traduction correcte est souvent identique au français (« Staff », « Format », « Photos »)."""
        k = cle(fr)
        return k in self.par_cle or k in self.commun

    def __call__(self, fr):
        """Traduction d'un passage, ou le français tel quel s'il n'y en a pas."""
        if not (fr or "").strip():
            return fr
        k = cle(fr)
        if k in self.par_cle:
            self.utilises.add(k)
            return self.par_cle[k]
        if k in self.commun:
            return self.commun[k]
        if fr not in self.manquants:
            self.manquants.append(fr)
        return fr

    @property
    def orphelins(self):
        """Traductions dont le texte français n'existe plus dans la fiche."""
        return [p["fr"] for p in self.ordre
                if p.get("fr") and p.get(self.lang) and cle(p["fr"]) not in self.utilises]


def _noeuds(nodes, tr):
    for n in nodes:
        if n.get("type") == "group":
            _noeuds(n.get("children", []), tr)
            continue
        n["html"] = tr(n["html"])
        _noeuds(n.get("children", []), tr)


def traduire(fiche, tr, lang="en"):
    """Copie de la fiche dont tous les textes sont passés par `tr`. L'original n'est pas touché."""
    f = copy.deepcopy(fiche)
    f["lang"] = lang
    f["title"] = tr(f["title"])
    if f.get("callout"):
        f["callout"] = tr(f["callout"])
    repli = UI.get(lang, {}).get("sections", {})
    for s in f.get("sections", []):
        # section standard dont le titre Notion n'est pas traduit : libellé de repli
        if s["title"] and not tr.connu(s["title"]) and s.get("key") in repli:
            s["title"] = repli[s["key"]]
        else:
            s["title"] = tr(s["title"])
        _noeuds(s.get("nodes", []), tr)
    _noeuds(f.get("media_nodes", []), tr)
    if f.get("media_title"):
        if not tr.connu(f["media_title"]) and repli.get("media"):
            f["media_title"] = repli["media"]
        else:
            f["media_title"] = tr(f["media_title"])
    for tb in f.get("tables", []):
        tb["headers"] = [tr(h) for h in tb["headers"]]
        tb["rows"] = [[tr(c) for c in r] for r in tb["rows"]]
    for l in f.get("site_links", []):
        l["text"] = tr(l["text"])
    for v in f.get("videos", []):
        if v.get("label"):
            v["label"] = tr(v["label"])
    return f


def segments(fiche):
    """Tous les passages traduisibles d'une fiche, dans l'ordre d'apparition, sans doublon."""
    out = []

    def add(s):
        if (s or "").strip() and s not in out:
            out.append(s)

    def noeuds(nodes):
        for n in nodes:
            if n.get("type") != "group":
                add(n["html"])
            noeuds(n.get("children", []))

    add(fiche["title"])
    if fiche.get("callout"):
        add(fiche["callout"])
    for s in fiche.get("sections", []):
        add(s["title"])
        noeuds(s.get("nodes", []))
    if fiche.get("media_title"):
        add(fiche["media_title"])
    noeuds(fiche.get("media_nodes", []))
    for tb in fiche.get("tables", []):
        for h in tb["headers"]:
            add(h)
        for r in tb["rows"]:
            for c in r:
                add(c)
    for l in fiche.get("site_links", []):
        add(l["text"])
    for v in fiche.get("videos", []):
        if v.get("label"):
            add(v["label"])
    return out

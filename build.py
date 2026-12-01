"""Génère le site des fiches techniques MadCityZen à partir de Notion.

Usage : NOTION_TOKEN=... python build.py [--only slug1,slug2]
Sortie : dossier out/ prêt à publier sur Cloudflare Pages. Cache : dossier .cache/.
"""
import argparse
import json
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

from mcz.notion import Notion, plain, file_url
from mcz.parse import FicheParser
from mcz.media import Media, key
from mcz import render, pdf, i18n
import hashlib

ROOT = Path(__file__).parent
OUT = ROOT / "out"
CACHE = ROOT / ".cache"
INDEX_PAGE = "8a50a915e7434ef39a6ac8d31fed6d21"          # « Fiches Descriptives Animations »
PHOTOS_DS = "15a9f3e2-8e61-483f-82bf-69ae5dcb4b1f"        # base « Photos Animations »
BASE_URL = "https://fiches.madcityzen.fr"
LOGO = "media/logo-mcz-2025.svg"  # renommer à chaque changement de logo (caches navigateurs)
LOGO_FFTB = "media/logo-fftb.png"  # badge Fédération Française de Team Building, affiché sur chaque fiche
PARSER_VERSION = 3  # à incrémenter quand la lecture des fiches change : force leur relecture

warnings = []


def log(*a):
    print(*a, flush=True)


def warn(msg):
    warnings.append(msg)
    log("  ⚠ " + msg)


def write_summary(lines):
    """Résumé affiché en haut de l'exécution, dans l'onglet Actions de GitHub."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()


def nid(x):
    return x.replace("-", "")


def page_title(p):
    for prop in p.get("properties", {}).values():
        if prop.get("type") == "title":
            return plain(prop["title"]).strip()
    return ""


def read_index(notion):
    """Ordre et catégories des fiches, tels qu'ils apparaissent dans la page Notion d'index."""
    order, cat = [], None

    def walk(blocks):
        nonlocal cat
        for b in blocks:
            t = b["type"]
            if t in ("heading_1", "heading_2", "heading_3"):
                txt = plain(b[t]["rich_text"]).strip()
                if txt:
                    cat = txt
            elif t == "link_to_page" and b["link_to_page"].get("page_id"):
                order.append((nid(b["link_to_page"]["page_id"]), cat))
            elif t == "child_page":
                order.append((nid(b["id"]), cat))
            elif t == "paragraph":
                for r in b["paragraph"]["rich_text"]:
                    if r.get("type") == "mention" and r["mention"].get("type") == "page":
                        order.append((nid(r["mention"]["page"]["id"]), cat))
            if b.get("_children"):
                walk(b["_children"])

    walk(notion.tree(INDEX_PAGE))
    seen, res = set(), []
    for pid, c in order:
        if pid not in seen:
            seen.add(pid)
            res.append((pid, c))
    return res


class PhotoLibrary:
    """Photos de la base « Photos Animations », par étiquette, avec cache par ligne."""

    def __init__(self, notion, media, state):
        self.notion, self.media = notion, media
        self.rows_state = state.setdefault("photo_rows", {})
        self.by_tag = {}

    def for_tag(self, tag):
        if tag in self.by_tag:
            return self.by_tag[tag]
        rows = self.notion.query_data_source(
            PHOTOS_DS,
            flt={"property": "Étiquettes", "select": {"equals": tag}},
            sorts=[{"timestamp": "created_time", "direction": "ascending"}])
        photos = []
        for row in rows:
            rid, edited = nid(row["id"]), row["last_edited_time"]
            st = self.rows_state.get(rid)
            keys = None
            if st and st["edited"] == edited:
                cached = [self.media.cached_image(k) for k in st["keys"]]
                if all(cached):
                    photos += cached
                    continue
            # sources : propriété fichiers + images du contenu de la page
            sources = []
            for prop in row.get("properties", {}).values():
                if prop.get("type") == "files":
                    for fobj in prop["files"]:
                        u = file_url(fobj)
                        if u:
                            sources.append(u)
            for b in self.notion.children(row["id"]):
                if b["type"] == "image":
                    u = file_url(b["image"])
                    if u:
                        sources.append(u)
            keys = []
            for i, u in enumerate(sources):
                k = key("photo", rid, i, edited)
                res = self.media.image(u, k)
                if res:
                    keys.append(k)
                    photos.append(res)
            self.rows_state[rid] = {"edited": edited, "keys": keys}
        self.by_tag[tag] = photos
        return photos


def build_fiche(notion, media, photos, state, cfg, pid, category):
    p = notion.page(pid)
    title = page_title(p) or cfg.get("title", "")
    edited = p["last_edited_time"]
    fstate = state.setdefault("fiches", {}).get(pid)

    if fstate and fstate["edited"] == edited and fstate.get("model") and fstate.get("v") == PARSER_VERSION:
        model = fstate["model"]
        # médias déjà préparés : on republie depuis le cache
        if model.get("cover_key"):
            c = media.cached_image(model["cover_key"], "c", (1600,))
            model["cover"] = "/" + c[1600] if c else None
        for v in model["videos"]:
            if v["kind"] == "file" and v.get("key"):
                r = media.video_file(None, v["key"])
                if r:
                    v["mp4"] = "/" + r["mp4"]
                    v["poster"] = "/" + r["poster"] if r.get("poster") else None
            if v["kind"] == "vimeo":
                vm = media.vimeo(v["link"])
                v["thumb"] = "/" + vm["thumb"] if vm.get("thumb") else None
    else:
        log(f"  · lecture Notion : {title}")
        parsed = FicheParser(notion).parse(notion.tree(pid))
        model = {k: parsed[k] for k in ("callout", "sections", "media_nodes", "media_title", "tables", "site_links")}
        # couverture (les fonds Notion génériques sont ignorés)
        model["cover"], model["cover_key"] = None, None
        cu = file_url(p.get("cover"))
        if cu and "/images/page-cover/" not in cu:
            ck = key("cover", pid, edited)
            c = media.image(cu, ck, "c", (1600,))
            if c:
                model["cover"], model["cover_key"] = "/" + c[1600], ck
        # vidéos
        vids = []
        for v in parsed["videos"]:
            if v["kind"] == "external" and "vimeo.com" in v["url"]:
                vm = media.vimeo(v["url"])
                vids.append({"kind": "vimeo", "link": vm["link"], "duration": vm.get("duration"),
                             "thumb": "/" + vm["thumb"] if vm.get("thumb") else None, "label": v.get("label")})
                if not vm.get("thumb"):
                    warn(f"{title} : miniature Vimeo introuvable ({vm['link']})")
            elif v["kind"] == "external":
                vids.append({"kind": "link", "link": v["url"], "label": v.get("label")})
            elif v["kind"] == "file":
                vk = key("video", v["block_id"], v.get("edited"))
                log(f"    vidéo Notion → conversion")
                r = media.video_file(v["url"], vk)
                if r:
                    vids.append({"kind": "file", "key": vk, "mp4": "/" + r["mp4"],
                                 "poster": "/" + r["poster"] if r.get("poster") else None, "label": v.get("label")})
                else:
                    warn(f"{title} : une vidéo Notion n'a pas pu être publiée (trop lourde ou illisible)")
        model["videos"] = vids
        # images placées directement dans le corps de la fiche → ajoutées à la galerie
        model["body_photo_keys"] = []
        for im in parsed["images"]:
            k = key("bodyimg", im["block_id"], im.get("edited"))
            if media.image(im["url"], k):
                model["body_photo_keys"].append(k)
        state["fiches"][pid] = {"edited": edited, "model": model, "v": PARSER_VERSION}

    # photos de la galerie
    gallery = []
    tags = cfg.get("photo_tags")
    if tags is None:
        tags = []
    for t in tags:
        gallery += photos.for_tag(t)
    gallery += [x for x in (media.cached_image(k) for k in model.get("body_photo_keys", [])) if x]
    gal =[{"w": g["w"], "h": g["h"], "800": "/" + g[800], "1600": "/" + g[1600]} for g in gallery]

    if not model["sections"]:
        warn(f"{title} : aucune section reconnue")
    return {**model, "id": pid, "title": title, "slug": cfg["slug"], "category": category or cfg.get("category", ""),
            "updated": edited, "photos": gal,
            "thumb": model.get("cover") or (gal[0]["800"] if gal else None)
                     or next((v.get("thumb") or v.get("poster") for v in model.get("videos", []) if v.get("thumb") or v.get("poster")), None)}


def make_pdfs(fiches, lang="fr", dest=None):
    """Résumé A4 imprimable de chaque fiche (out/[langue/]pdf/<slug>.pdf), mis en cache selon son contenu."""
    dest = dest if dest is not None else OUT / "pdf"
    fdir = OUT / "assets"
    fdir.mkdir(exist_ok=True)
    for w in (ROOT / "assets" / "fonts").glob("*.woff2"):
        shutil.copy2(w, fdir / w.name)
    dest.mkdir(parents=True, exist_ok=True)
    pcache = CACHE / "pdf"
    pcache.mkdir(exist_ok=True)
    todo = []
    for f in fiches:
        doc = pdf.page(f, LOGO, BASE_URL, LOGO_FFTB, lang)
        h = hashlib.sha256(doc.encode()).hexdigest()[:20]
        cached = pcache / f"{h}.pdf"
        if cached.exists():
            shutil.copy2(cached, dest / f"{f['slug']}.pdf")
        else:
            todo.append((f, doc, cached))
    log(f"PDF ({lang}) : {len(fiches) - len(todo)} en cache, {len(todo)} à générer")
    if not todo:
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page()
        for f, doc, cached in todo:
            src = OUT / f"__pdf_{lang}_{f['slug']}.html"
            src.write_text(doc, encoding="utf-8")
            try:
                pg.goto(src.resolve().as_uri())
                pg.wait_for_function("window.__fit", timeout=30000)
                fit = pg.evaluate("window.__fit")
                if fit.get("over"):
                    warn(f"{f['slug']} : le résumé PDF déborde d'une page")
                pg.pdf(path=str(cached), format="A4", print_background=True, prefer_css_page_size=True)
                shutil.copy2(cached, dest / f"{f['slug']}.pdf")
            except Exception as e:
                warn(f"{f['slug']} : PDF non généré ({e})")
            finally:
                src.unlink(missing_ok=True)
        browser.close()


def write_middleware(site):
    """Fonction Cloudflare exécutée à chaque requête : consigne noindex sur toute réponse,
    et redirection de l'adresse technique *.pages.dev vers le domaine définitif (une fois actif)."""
    fdir = ROOT / "functions"
    fdir.mkdir(exist_ok=True)
    redirect = "true" if site.get("redirect_pages_dev") else "false"
    (fdir / "_middleware.js").write_text(f"""const ROBOTS = "{render.ROBOTS}";
const REDIRECT = {redirect};
const DOMAIN = "{site['custom_domain']}";
export async function onRequest(ctx) {{
  const url = new URL(ctx.request.url);
  if (REDIRECT && url.hostname.endsWith(".pages.dev")) {{
    return Response.redirect("https://" + DOMAIN + url.pathname + url.search, 301);
  }}
  const res = await ctx.next();
  const out = new Response(res.body, res);
  out.headers.set("X-Robots-Tag", ROBOTS);
  return out;
}}
""", encoding="utf-8")


def ecrire_segments(fiches, lang):
    """Crée ou complète config/<langue>/<slug>.json avec les passages à traduire.

    Les traductions déjà saisies sont conservées (correspondance sur le texte français
    normalisé) ; les passages disparus de la fiche sortent du fichier."""
    dossier = ROOT / "config" / lang
    dossier.mkdir(parents=True, exist_ok=True)
    commun = i18n.glossaire(dossier / "_commun.json", lang)
    for f in fiches:
        chemin = dossier / f"{f['slug']}.json"
        connus = {}
        if chemin.exists():
            for p in json.loads(chemin.read_text(encoding="utf-8")).get("segments", []):
                if p.get("fr") and p.get(lang):
                    connus[i18n.cle(p["fr"])] = p[lang]
        # les passages déjà couverts par le glossaire commun n'ont pas à être répétés ici
        segs = [{"fr": s, lang: connus.get(i18n.cle(s), "")} for s in i18n.segments(f)
                if i18n.cle(s) in connus or i18n.cle(s) not in commun]
        chemin.write_text(json.dumps({
            "_doc": f"Traduction {lang} de « {f['title']} ». Remplir le champ \"{lang}\" de chaque passage"
                    f" en gardant les balises HTML du français ; un passage laissé vide est publié en"
                    f" français. Ne pas modifier le champ \"fr\" : il sert à retrouver le passage.",
            "slug": f["slug"], "segments": segs}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        log(f"  config/{lang}/{f['slug']}.json : {sum(1 for s in segs if s[lang])}/{len(segs)} passage(s) traduits")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="slugs séparés par des virgules (test)")
    ap.add_argument("--segments", metavar="LANGUE",
                    help="écrit les passages à traduire dans config/LANGUE/ puis s'arrête (ne publie rien)")
    args = ap.parse_args()

    cfg_path = ROOT / "config" / "fiches.json"
    cfg_doc = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg_list = cfg_doc["fiches"]
    cfg_by_id = {c["id"]: c for c in cfg_list}
    # Adresses déjà enregistrées : elles ont pu être envoyées à des clients, donc elles doivent
    # toutes être republiées (voir le garde-fou plus bas). Une fiche « retiree » en est exclue.
    enregistrees = {c["slug"] for c in cfg_list if not c.get("retiree")}
    nouvelles = []
    CACHE.mkdir(exist_ok=True)
    state_path = CACHE / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    state.setdefault("fiches", {})

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    notion = Notion()
    media = Media(CACHE, OUT, log)
    photos = PhotoLibrary(notion, media, state)

    log("Lecture de l'index Notion…")
    try:
        order = read_index(notion)
    except Exception as e:
        warn(f"index Notion illisible ({e}) : ordre de la configuration utilisé")
        order = [(c["id"], c["category"]) for c in cfg_list]
    known = {pid for pid, _ in order}
    for c in cfg_list:  # fiches configurées absentes de l'index : conservées à la fin
        if c["id"] not in known:
            order.append((c["id"], c["category"]))

    only = set(args.only.split(",")) if args.only else None
    used_slugs = {c["slug"] for c in cfg_list}
    fiches = []
    for pid, cat in order:
        cfg = cfg_by_id.get(pid)
        if cfg and cfg.get("retiree"):
            log(f"• {cfg['slug']} : retirée du site (\"retiree\": true), non publiée")
            continue
        if not cfg:
            try:
                t = page_title(notion.page(pid))
            except Exception:
                continue
            slug = slugify(t.split(" - ")[0]) or pid
            if slug in used_slugs:
                slug = slugify(t) or pid
            used_slugs.add(slug)
            cfg = {"id": pid, "slug": slug, "title": t, "category": cat or "", "photo_tags": []}
            nouvelles.append(cfg)
            warn(f"nouvelle fiche « {t} » publiée à /{slug} : adresse figée dans config/fiches.json, "
                 f"ajoutez son étiquette de la base « Photos Animations » (photo_tags)")
        if only and cfg["slug"] not in only:
            continue
        log(f"• {cfg['slug']}")
        try:
            f = build_fiche(notion, media, photos, state, cfg, pid, cat)
        except Exception as e:
            warn(f"{cfg['slug']} : erreur, fiche ignorée ({e})")
            continue
        fiches.append(f)

    # Garde-fou : ne jamais publier un site où manque une fiche déjà enregistrée. Chaque publication
    # remplace le site entier : une fiche absente deviendrait une adresse morte, alors qu'elle a
    # peut-être déjà été envoyée à des clients. Mieux vaut garder la version précédente en ligne.
    manquantes = sorted(enregistrees - {f["slug"] for f in fiches}) if not only else []
    if manquantes:
        texte = [f"**Publication annulée** : {len(manquantes)} fiche(s) déjà enregistrée(s) n'ont pas pu être générées.",
                 "Les publier aurait retiré du site des adresses peut-être déjà envoyées à des clients :",
                 "",
                 *[f"- /{s}" for s in manquantes],
                 "",
                 "Corriger la cause (voir les avertissements ci-dessous) puis relancer la publication ;",
                 "ou, si la fiche doit vraiment quitter le site, ajouter `\"retiree\": true` à son entrée",
                 "dans `config/fiches.json`. La version précédente du site reste en ligne."]
        log("")
        for ligne in texte:
            log(ligne.replace("**", "").replace("`", ""))
        for w in warnings:
            log("  - " + w)
        write_summary(["### ⛔ Publication annulée", "", *texte, "",
                       *[f"- ⚠ {w}" for w in warnings]])
        sys.exit(1)

    if args.segments:
        log(f"\nPassages à traduire ({args.segments}) :")
        ecrire_segments(fiches, args.segments)
        return

    (OUT / "media").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "assets" / "logo-madcityzen.svg", OUT / LOGO)
    shutil.copy2(ROOT / "assets" / "logo-fftb.png", OUT / LOGO_FFTB)
    # photos sources déposées via Claude (référencées en images externes dans Notion)
    if (ROOT / "assets" / "uploads").exists():
        shutil.copytree(ROOT / "assets" / "uploads", OUT / "uploads")
    # Traductions disponibles : config/<langue>/<slug>.json. Une fiche sans fichier reste
    # publiée en français uniquement ; un passage sans traduction est publié en français.
    traductions, etat_trad = {}, []
    for lang in i18n.LANGS:
        if lang == "fr" or not (ROOT / "config" / lang).is_dir():
            continue
        commun = i18n.glossaire(ROOT / "config" / lang / "_commun.json", lang)
        traduites = []
        for f in fiches:
            chemin = ROOT / "config" / lang / f"{f['slug']}.json"
            if not chemin.exists():
                continue
            try:
                dico = i18n.Dico.charger(chemin, lang, commun)
            except Exception as e:
                warn(f"{f['slug']} : traduction {lang} illisible, fiche non publiée dans cette langue ({e})")
                continue
            traduites.append(i18n.traduire(f, dico, lang))
            total = len(i18n.segments(f))
            if dico.manquants:
                warn(f"{f['slug']} : {len(dico.manquants)} passage(s) sur {total} sans traduction {lang}, publiés en français")
            if dico.orphelins:
                warn(f"{f['slug']} : {len(dico.orphelins)} traduction(s) {lang} ne correspondent plus au texte français")
            etat_trad.append({"slug": f["slug"], "langue": lang, "passages": total,
                              "traduits": total - len(dico.manquants),
                              "sans_traduction": dico.manquants, "orphelins": dico.orphelins})
        if traduites:
            traductions[lang] = traduites
            log(f"{lang} : {len(traduites)} fiche(s) traduite(s)")

    alt_accueil = next((f"/{lang}/" for lang in traductions), None)
    traduits = {lang: {f["slug"] for f in fs} for lang, fs in traductions.items()}

    make_pdfs(fiches)
    for f in fiches:
        has_pdf = (OUT / "pdf" / f"{f['slug']}.pdf").exists()
        alt = next((f"/{lang}/{f['slug']}" for lang in traductions if f["slug"] in traduits[lang]), None)
        (OUT / f"{f['slug']}.html").write_text(
            render.page(f, LOGO, f"/pdf/{f['slug']}.pdf" if has_pdf else None, LOGO_FFTB, alt=alt), encoding="utf-8")
    for lang, fs in traductions.items():
        ldir = OUT / lang
        ldir.mkdir(exist_ok=True)
        make_pdfs(fs, lang, ldir / "pdf")
        for f in fs:
            has_pdf = (ldir / "pdf" / f"{f['slug']}.pdf").exists()
            (ldir / f"{f['slug']}.html").write_text(
                render.page(f, LOGO, f"/{lang}/pdf/{f['slug']}.pdf" if has_pdf else None, LOGO_FFTB,
                            lang=lang, alt=f"/{f['slug']}"), encoding="utf-8")
        (ldir / "index.html").write_text(render.index(fs, LOGO, BASE_URL, lang=lang, alt="/"), encoding="utf-8")
    site = json.loads((ROOT / "config" / "site.json").read_text(encoding="utf-8"))
    cat_dir = OUT / site["catalogue_path"]
    cat_dir.mkdir()
    # page d'accueil : liste publique de toutes les fiches (non indexée, comme tout le site)
    catalogue = render.index(fiches, LOGO, BASE_URL, alt=alt_accueil)
    (OUT / "index.html").write_text(catalogue, encoding="utf-8")
    # ancienne adresse interne conservée (même contenu) ; elle héberge aussi le rapport
    (cat_dir / "index.html").write_text(catalogue, encoding="utf-8")
    # page d'erreur neutre
    (OUT / "404.html").write_text(render.blank(LOGO), encoding="utf-8")
    # les robots doivent pouvoir lire la consigne noindex : on ne bloque pas l'accès
    (OUT / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    (OUT / "_headers").write_text(f"/*\n  X-Robots-Tag: {render.ROBOTS}\n  Referrer-Policy: no-referrer\n\n/media/*\n  Cache-Control: public, max-age=604800\n")
    write_middleware(site)
    (cat_dir / "rapport-publication.json").write_text(json.dumps({
        "fiches": len(fiches), "appels_notion": notion.calls,
        "avertissements": warnings,
        "traductions": etat_trad,
        "detail": [{"slug": f["slug"], "titre": f["title"], "photos": len(f["photos"]), "videos": len(f["videos"]),
                    "sections": [s["title"] for s in f["sections"]]} for f in fiches],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    media.save_meta()
    state_path.write_text(json.dumps(state, ensure_ascii=False))
    # Adresse des nouvelles fiches figée dans la configuration : le workflow enregistre ce fichier
    # dans le dépôt, pour qu'un titre retouché dans Notion ne change plus l'adresse publiée.
    if nouvelles and not only:
        cfg_doc["fiches"] = cfg_list + nouvelles
        cfg_path.write_text(json.dumps(cfg_doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        log(f"\nconfig/fiches.json : adresse figée pour {len(nouvelles)} nouvelle(s) fiche(s).")
    n_files = sum(1 for _ in OUT.rglob("*") if _.is_file())
    log(f"\n{len(fiches)} fiches générées, {n_files} fichiers, {notion.calls} appels Notion.")
    if warnings:
        log(f"\n{len(warnings)} avertissement(s) :")
        for w in warnings:
            log("  - " + w)
    write_summary([f"### {len(fiches)} fiches publiées", ""] + [f"- ⚠ {w}" for w in warnings])
    if len(fiches) == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

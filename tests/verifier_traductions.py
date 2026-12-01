"""Contrôle des fichiers de traduction : doublons, passages vides, balises perdues.

Sort en erreur si un fichier est fautif, pour pouvoir être enchaîné avant un commit.
Usage : python tests/verifier_traductions.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcz import i18n  # noqa: E402


def main():
    fautes = []
    fichiers = 0
    for dossier in sorted((ROOT / "config").glob("*")):
        if not dossier.is_dir() or dossier.name not in i18n.LANGS:
            continue
        lang = dossier.name
        for chemin in sorted(dossier.glob("*.json")):
            fichiers += 1
            nom = f"config/{lang}/{chemin.name}"
            try:
                doc = json.loads(chemin.read_text(encoding="utf-8"))
            except Exception as e:
                fautes.append(f"{nom} : JSON illisible ({e})")
                continue
            segs = doc.get("segments")
            if not isinstance(segs, list) or not segs:
                fautes.append(f"{nom} : aucun passage")
                continue
            if chemin.name != "_commun.json" and doc.get("slug") != chemin.stem:
                fautes.append(f"{nom} : le slug « {doc.get('slug')} » ne correspond pas au nom du fichier")
            cles = [i18n.cle(s.get("fr", "")) for s in segs]
            for c in sorted({c for c in cles if cles.count(c) > 1}):
                fautes.append(f"{nom} : passage en double → {c[:60]!r}")
            for s in segs:
                fr, en = s.get("fr", ""), s.get(lang, "")
                if not fr.strip():
                    fautes.append(f"{nom} : un passage a un français vide")
                elif not en.strip():
                    fautes.append(f"{nom} : sans traduction → {fr[:60]!r}")
                else:
                    perdues = [t for t in set(re.findall(r"<(\w+)", fr)) if f"<{t}" not in en]
                    if perdues:
                        fautes.append(f"{nom} : balises {perdues} perdues → {fr[:50]!r}")
    for f in fautes:
        print("  ✗ " + f)
    print(f"{fichiers} fichier(s) de traduction, {len(fautes)} faute(s)")
    sys.exit(1 if fautes else 0)


if __name__ == "__main__":
    main()

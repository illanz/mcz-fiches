# Fiches techniques MadCityZen

Site des fiches techniques des animations, généré automatiquement depuis Notion
(page « Fiches Descriptives Animations » et base « Photos Animations ») et publié sur
Cloudflare Pages : **https://fiches.madcityzen.fr**

## Au quotidien

- **Modifier une fiche** : modifier la page dans Notion. Le site se met à jour seul 3 fois par jour.
- **Ajouter des photos** : ajouter une ligne dans « Photos Animations » avec la bonne étiquette.
- **Publier tout de suite** : GitHub → onglet **Actions** → « Publier les fiches techniques »
  → **Run workflow**. C'est la seule façon d'avoir une modification en ligne à l'heure voulue :
  les 3 publications automatiques sont programmées vers 4h45, 11h45 et 16h45 (heure de Paris,
  une heure plus tard en été), mais GitHub les lance souvent avec plusieurs heures de retard —
  ces derniers mois elles partaient plutôt vers 12h30, 19h30 et 23h30. Une modification faite
  le matin n'est donc pas forcément en ligne avant le milieu de la journée.
- **Lien d'une fiche** : `https://fiches.madcityzen.fr/<nom-de-la-fiche>`.
- **Toutes les fiches** : `https://fiches.madcityzen.fr/` liste les fiches par catégorie (vignettes,
  navigation par catégorie, recherche). Elle peut être communiquée aux agences et revendeurs ; comme
  le reste du site, elle n'est jamais indexée par les moteurs de recherche.
- **Résumé PDF** : chaque fiche propose en haut « Télécharger la fiche PDF » et « Imprimer ». Le PDF
  (une page A4 : infos pratiques, résumé du déroulé, photos, QR code) est régénéré automatiquement
  quand la fiche change : `https://fiches.madcityzen.fr/pdf/<nom-de-la-fiche>.pdf`.
- **Logo** : `assets/logo-madcityzen.svg` (version rose / violet / bleu de la charte). En cas de
  changement de logo, changer aussi le nom `LOGO` dans `build.py` pour forcer la mise à jour des navigateurs.
- **Rapport de la dernière publication** : `https://fiches.madcityzen.fr/<catalogue_path>/rapport-publication.json`
  (adresse interne, voir `config/site.json`).

## Ajouter une nouvelle fiche

1. Créer la page dans Notion et l'ajouter dans la page « Fiches Descriptives Animations ».
2. À la publication suivante, elle apparaît automatiquement, à une adresse déduite de son titre.
   La publication inscrit aussitôt cette adresse dans `config/fiches.json` (commit automatique
   « Fige l'adresse des nouvelles fiches publiées ») : le titre peut ensuite être retouché dans
   Notion sans que l'adresse change.
3. Pour afficher sa galerie photo, compléter son `photo_tags` dans `config/fiches.json` avec son
   étiquette « Photos Animations ». Le résumé de chaque publication (onglet Actions) signale les
   fiches concernées.

⚠ Ne jamais modifier le `slug` d'une fiche existante : c'est l'adresse déjà envoyée aux clients.

## Version anglaise d'une fiche

Une fiche traduite est publiée à `https://fiches.madcityzen.fr/en/<nom-de-la-fiche>`, avec son
propre résumé PDF, et un bouton **English / Français** relie les deux versions. L'adresse française
ne change pas. Les fiches sans traduction n'apparaissent qu'en français, et `/en/` ne liste que
celles qui sont traduites.

Le texte anglais vit dans `config/en/<nom-de-la-fiche>.json` : une liste de passages
`{"fr": …, "en": …}`, relue et corrigée à la main, qu'aucun automatisme ne réécrit.

1. **Préparer les passages** : `NOTION_TOKEN=… python build.py --only <fiche> --segments en`
   crée ou complète le fichier avec le texte français à traduire. Les traductions déjà saisies
   sont conservées, les passages disparus de Notion sont retirés.
2. **Traduire** : remplir le champ `en` de chaque passage, en gardant les balises HTML présentes
   dans le français (`<strong>`, `<a href…>`, `<br>`). Un passage laissé vide est publié en français.
3. **Publier** : rien de particulier, la publication suivante s'en charge.

Le texte français sert de clé de correspondance, mise en forme et espaces ignorés : retoucher un
gras dans Notion ne fait pas perdre la traduction. En revanche, si le texte français change
vraiment, le passage repasse en français et le résumé de la publication le signale — plutôt que
de laisser en ligne une version anglaise périmée. Le détail est dans `rapport-publication.json`
(nombre de passages, lesquels ne sont pas traduits, lesquels ne correspondent plus).

## Retirer une fiche du site

Ajouter `"retiree": true` à son entrée dans `config/fiches.json`. Sans cela, une fiche enregistrée
qui ne peut plus être générée (page Notion supprimée, contenu illisible) **annule la publication**
au lieu de disparaître du site : la version précédente reste en ligne et son adresse continue de
répondre. Le résumé de l'exécution indique quelle fiche est en cause.

Retirer une fiche rend son adresse indisponible : à ne faire que si plus aucun client ne l'a.

## Fonctionnement

- `build.py` lit Notion (jeton `NOTION_TOKEN`, lecture seule), prépare photos (800 et 1600 px),
  couvertures, miniatures Vimeo et vidéos Notion (converties en MP4 ≤ 24 Mo), puis génère `out/`.
- Le texte est repris **tel quel** de Notion ; toute section non standard est conservée.
- Un cache évite de retraiter ce qui n'a pas changé.
- Avant chaque publication, `tests/test_offline.py` vérifie la lecture et le rendu d'une fiche type
  sans appeler Notion ; s'il échoue, rien n'est publié.
- Non-référencement : balise `robots` et en-tête `X-Robots-Tag` (noindex, nofollow, noarchive,
  nosnippet, noimageindex) sur toutes les réponses, y compris photos et vidéos ; `robots.txt` laisse
  passer les robots pour qu'ils lisent cette consigne ; page d'erreur neutre ; l'adresse technique `*.pages.dev` redirige vers le domaine (`redirect_pages_dev`).
- Secrets GitHub nécessaires : `NOTION_TOKEN`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`.

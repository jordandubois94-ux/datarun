# 30 décembre 2026 : le plan suit ce que tu cours vraiment
- La règle des +10 % part des heures vraiment courues (`datarun/volume.py`). Après une synchro, si moins de 80 % du plan a été couru ces 3
  dernières semaines, la semaine en cours et la suivante sont allégées. Club, courses et séances que tu as choisies : jamais touchés.
- Une séance écourtée s'affiche « Faite en partie », avec le détail (« 65 min sur 90 »).
- L'appli ne répond plus aux autres appareils du wifi. Le téléphone passe par « Mes agents » (Tailscale). À rouvrir dans Réglages si besoin.

# DATARUN — version 4 (3 décembre 2026)

## Atmosphère « Topo »
Une feuille de carte la nuit : noir, blanc cassé, gris, or ; un seul rouge sourd pour les alertes. Plus de cartes ni de pastilles :
des filets fins et du texte. Polices embarquées : Big Shoulders (titres, chiffres), IBM Plex Mono (repères), Instrument Serif italique
(accents), Inter (texte). Couleurs dans `datarun/ui/theme.py`, style dans `static/style.css` (bloc « Atmosphère Topo » en fin de fichier).
- Accueil : le vrai relief du Grand Ballon en courbes de niveau, ton parcours en or, une lumière qui suit la souris (`static/topo.js`).
- Parcours 3D bioluminescent : courbes bleu-vert, parcours or, halo bloom (three r170, `static/vendor/postprocessing`).
- Versions d'avant : `.superpowers/sauvegardes/avant-topo/` et `.superpowers/sauvegardes/avant-bioluminescent/`.

# DATARUN — version 3 (2 décembre 2026)

## Habillage sombre, esprit Raycast
Fond presque noir, surfaces étagées, filets fins, texte blanc cassé. Barre latérale avec toutes les pages sur ordinateur, barre du bas au
téléphone. Une pastille de couleur par page (`PAGES_ICO`) et une couleur par type de séance (`SEANCE_COL`) dans `datarun/ui/theme.py`.
Style dans `datarun/ui/static/style.css`. Version claire d'avant : `.superpowers/sauvegardes/avant-sombre/`.

## Site plus vif
- Accueil : la semaine se parcourt (clic sur un jour, flèches pour changer de semaine). La synchro ne redessine la page que s'il y a du nouveau.
- Dessin d'une séance prévue (échauffement, efforts, récups) : `datarun/ui/seance_dessin.py`, utilisé sur l'accueil et dans le plan.
- Plan : les 20 semaines en barres, un clic mène à la semaine. Débrief : courbe dans le résumé, flèches du clavier pour changer de séance.
- Séances regroupées par semaine, avec totaux. Nombres écrits à la française (`theme.nb`).
- Menu écrit dans la page et non par Vue, avec transitions entre pages (`theme.apply`, `theme.nav`) : il ne clignote plus.
- Version d'avant : `.superpowers/sauvegardes/avant-peaufinage/`.

## Courses, forme, bilans, technique, sauvegardes
- Courses (`/courses`), forme du matin et bilan sur l'accueil, Analyse en trois vues (Charge, Technique, Récupération).
- Sauvegarde quotidienne dans `data/sauvegardes`, copie possible ailleurs (Réglages).

## Montre, descentes, feuille de route, bilan du dimanche, téléphone
- Montre : `datarun/montre.py`, `ui/montre_view.py`, `ui/page_montre.py`. Passe par le calendrier Garmin ; ne supprime que ce que l'appli a créé.
- Descentes : `datarun/descente.py`. Bilan : `datarun/hebdo.py`. Feuille : `datarun/ui/feuille.py` (`/feuille`).
- Téléphone : code à scanner dans Réglages, appli installable, Tailscale pour l'extérieur. Essais de code limités (`ui/access.py`).
- Démarrage avec Windows : interrupteur dans Réglages (`datarun/demarrage.py`, `demarrer.pyw`). Version d'avant : `.superpowers/sauvegardes/avant-montre/`.

## Navigation, recherche et niveau
- Menu en 5 rubriques avec onglets (`theme.HUBS`), bouton retour et croix sur chaque fenêtre (`static/nav.js`).
- Recherche dans tout le site (Ctrl K) : `datarun/recherche.py`. Une nouvelle page s'ajoute à `HUBS` et à `recherche.PAGES`.
- Pages longues découpées avec `theme.sections([...])` ; `?onglet=Nom` ouvre le bon onglet.
- Mon niveau : `datarun/niveau.py`, `datarun/ui/page_niveau.py`. Version d'avant : `.superpowers/sauvegardes/avant-recherche/`.

## Débrief de séance
Page `/debrief` (`datarun/debrief.py`, `datarun/ui/page_debrief.py`) : la dernière sortie analysée en détail. Courbes de la montre,
répétitions reconnues à partir des tours, zones, allures, comparaison, commentaire. Version d'avant : `.superpowers/sauvegardes/avant-debrief/`.

## Corps (page `/sante`)
- Corps humain réel : 80 structures environ (muscles, os, tendons, ligaments), vues Muscles / Os / Peau.
- Survol : zoom sur le point visé et fiche illustrée. Clic : « j'ai mal ici », puis niveau d'alerte et adaptation du plan.
- `datarun/anatomie.py` : noms français, zone, rôle en course. `static/anatomie.js` : visualiseur.
- Images Wikimedia Commons, auteur et licence dans `static/anatomie/images.json`.

## Parcours (page `/parcours`)
- Relief réel et photo aérienne IGN, déplacement libre, survol guidé, profil lié, heures de passage visées.
- **Tracé provisoire** : le GPX officiel n'est publié que quelques jours avant la course (appli Livio). Il s'importe sur la page
  et remplace le tracé partout (`data/parcours.json`).
- `datarun/course_profile.py` : tracé, profil, import. `static/parcours.js` : carte 3D.

## Plan modifiable et pronostic
- Page Plan : clic pour modifier, glisser-déposer pour déplacer ou échanger, clic sur un jour pour ajouter, annulation.
  `datarun/plan_edit.py` passe par `plan_engine.apply_many` (limites de sécurité + journal).
- Après une douleur guérie, la page propose de remettre les séances d'origine.
- Pronostic du temps de course : `datarun/forecast.py`, affiché sur Aujourd'hui, Analyse et Jour de course.
- Sauvegarde d'avant : `.superpowers/sauvegardes/avant-edition-plan/`.

## Plan de course et suppression d'une douleur
- Jour de course : plan par tronçons modifiable (`datarun/race_plan.py`, `datarun/ui/race_plan_view.py`), trois allures,
  nourriture à remplir, annulation. La carte 3D utilise ses horaires.
- Corps : « Supprimer » une douleur signalée par erreur, avec remise des séances allégées.
- Sauvegarde d'avant : `.superpowers/sauvegardes/avant-plan-course/`.

## Muscu
- Page Muscu (`/muscu`) : créer, modifier, dupliquer ses séances ; les faire série par série avec minuteur de repos ; les placer
  dans le plan (jours répétés) ; progression par exercice. `datarun/muscu.py`, `datarun/ui/page_muscu.py`.
- La séance en cours est enregistrée à chaque case : rien n'est perdu si le téléphone se verrouille.
- Sauvegarde d'avant : `.superpowers/sauvegardes/avant-muscu/`.

## Infos officielles corrigées (grandballon.com, relevé le 02/12/2026)
Départ et arrivée au Markstein (Hôtel Wolf), pas à Oderen. 5 h (vague 1) ou 5 h 15 (vague 2), limite 17 h, 79,9 km et 3 503 m D+
annoncés (provisoires), 7 ravitos, altitude max 1 340 m. Liste du matériel obligatoire mise à jour.

## Refaire les données (inutile au quotidien)
`tools/build_body.py`, `tools/fetch_images.py`, `tools/build_terrain.py` : voir l'en-tête de chaque fichier.

## Revenir en arrière
L'ancienne version complète est dans `.superpowers/sauvegardes/avant-v3/`.

## Tester avec une date simulée
`DATARUN_TODAY=2027-01-27` et `DATARUN_DATA=<dossier>` (base séparée) en variables d'environnement.

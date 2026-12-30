# DATARUN

**Mon coach de trail, sur mon PC.** Un site personnel qui lit ma montre Garmin, construit mon programme, analyse chaque séance et me prépare pour un seul objectif : finir le **Trail du Grand Ballon**, 80 km et 3 500 m de montée, le 24 avril 2027.

Il tourne chez moi. Mes données restent sur mon ordinateur, il n'y a ni compte à créer ni abonnement.

![La page d'accueil](docs/captures/accueil.jpg)

> Toutes les captures montrent un coureur inventé (`tools/demo.py`), pas mes vraies données.

## Pourquoi ce projet

Je cours vite sur le plat. Mais un 80 km en montagne demande autre chose : du volume, de la pente, des descentes, et surtout de ne pas se blesser. Je voulais un outil qui réunisse un **coach** (quoi faire aujourd'hui) et un **datacoach** (ce que disent mes chiffres), qui s'adapte à ma vie et qui explique ses décisions.

## Ce qu'il fait

### Ma journée d'un coup d'œil
La semaine se parcourt jour par jour. Chaque séance de course au contenu connu est dessinée, échauffement, efforts et récups, avec le repère à tenir. Tout est sombre, au clavier comme à la souris (`Ctrl K` pour chercher ou agir).

### Un programme de 20 semaines qui s'adapte
- Il tient compte de mes séances de club, de mes jours disponibles et du terrain que j'ai sous la main.
- Il bouge selon ce que j'ai vraiment fait, ma forme du matin, mes douleurs et mes autres courses.
- Je modifie tout à la souris. S'il y a un risque, il me prévient, et je décide.

![Le plan](docs/captures/plan.jpg)

### Un débrief après chaque séance
Courbes de vitesse, cardio, cadence et altitude, répétitions reconnues toutes seules, temps par zone, comparaison avec les séances semblables, et un commentaire clair : ce qui va, ce qui est à travailler, la suite.

![Le débrief d'une séance](docs/captures/debrief.jpg)

![Les courbes](docs/captures/courbes.jpg)

### Mon niveau et ma progression
VO2max, vitesse, seuil, endurance, volume, montée, descente : où j'en suis, et ce qui a changé en 3 mois et en un an.

![Mon niveau](docs/captures/niveau.jpg)

### La course en 3D
Le vrai relief des Vosges, à survoler, avec mes heures de passage, mon plan de course et une feuille de route à imprimer pour moi et pour mes proches.

![Le parcours en 3D](docs/captures/parcours.jpg)

### Un corps en 3D pour dire où j'ai mal
Je clique sur le muscle, je réponds à quelques questions, et le plan s'allège. Ce n'est pas un diagnostic : au-delà d'un certain niveau, il m'envoie voir un professionnel.

![Le corps en 3D](docs/captures/corps.jpg)

### Et aussi
- **Montre** : j'envoie la séance de mon choix sur ma Garmin d'un bouton, et je la retire d'un autre.
- **Bilan du dimanche**, écrit tout seul.
- **Forme du matin** : sommeil, Body Battery et cardio de repos réunis dans un score.
- **Muscu** : mes séances, mes charges, un minuteur de repos.
- **Autres courses** : le plan s'allège avant et après chacune.
- **Recherche** dans tout le site, même avec des fautes de frappe.
- **Téléphone** : s'installe comme une appli, avec un code d'accès.
- **Sauvegarde** automatique chaque jour.

## Les règles qu'il ne contourne pas de lui-même

- Pas plus de **+10 %** de volume par rapport aux 3 semaines précédentes.
- **Jamais deux séances dures** deux jours de suite.
- **Aucune séance dure** pendant une douleur.
- Une séance ratée n'est pas empilée sur les suivantes.
- Le passé n'est jamais réécrit, et chaque changement garde sa raison.

## L'installer

Il faut Windows, Python 3.14 et une montre Garmin reliée à Garmin Connect.

```powershell
git clone https://github.com/jordandubois94-ux/datarun.git
cd datarun
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe garmin_connexion.py   # une seule fois, pour se connecter à Garmin
```

Pour l'avoir comme une vraie appli : `.venv\Scripts\python.exe tools\installer_raccourci.py` crée un raccourci **DATARUN** sur le Bureau et dans le menu Démarrer. Il ouvre l'appli dans sa propre fenêtre, démarre le serveur en fond si besoin et le relance tout seul quand le code a changé. (`lancer.bat` marche toujours, avec la console.) Dans Réglages, on peut le faire démarrer avec le PC et scanner un code pour l'ouvrir sur le téléphone.

Le mot de passe Garmin n'est jamais enregistré. Seuls des jetons de connexion sont gardés, hors du projet, dans `~/.garminconnect`.

### L'essayer sans montre

```powershell
.venv\Scripts\python.exe tools/demo.py
$env:DATARUN_DATA="demo"; $env:DATARUN_TODAY="2027-01-27"; $env:DATARUN_PORT="8090"
.venv\Scripts\python.exe app.py
```

Si tu es déjà connecté à Garmin sur ce PC, la page d'accueil lance une synchro : la démo recevrait alors tes vraies sorties.

### L'adapter à une autre course

Les dates, la distance et les volumes sont dans `datarun/config.py`, tes lieux d'entraînement dans `data/perso.json` (`cote_courte`, `cote_longue`), les semaines types dans `datarun/plan_engine.py`. Le tracé s'importe en GPX depuis la page Parcours. Le relief fourni est celui des Vosges, `tools/build_terrain.py` sert à en fabriquer un autre.

## Comment c'est fait

| Dossier | Contenu |
|---|---|
| `app.py` | Lance le site |
| `datarun/` | La logique : plan, adaptation, analyse, Garmin, douleurs, courses |
| `datarun/ui/` | Les pages, en [NiceGUI](https://nicegui.io), et la 3D en [three.js](https://threejs.org) |
| `tests/` | Plus de 250 tests |
| `tools/` | Démo, et fabrication du corps 3D, des images et du relief |
| `datarun/coach_tools.py` | Des commandes pour lire les chiffres et modifier le plan, avec les mêmes règles de sécurité |

Les données sont dans un fichier SQLite, sur le PC. Le site n'utilise aucune clé d'API et aucune IA : ses commentaires viennent de règles lisibles dans le code.

```powershell
.venv\Scripts\python.exe -m pytest -q
```

## Vie privée

Le dossier `data/` (séances, sommeil, douleurs, lieux, code d'accès), les sauvegardes et les consignes personnelles du coach ne sont **pas** dans ce dépôt, et ne doivent jamais y être.

## Limites

- Les niveaux, allures, zones et pronostics sont des **estimations**, pas un test de labo ni un avis médical.
- Le tracé du Grand Ballon est **provisoire** tant que l'organisateur n'a pas publié le GPX.
- La connexion à Garmin passe par une bibliothèque non officielle, [python-garminconnect](https://github.com/cyberjunky/python-garminconnect) : elle peut cesser de marcher si Garmin change son site.
- Projet personnel, sans lien avec Garmin ni avec l'organisation de la course.

## Crédits

- Corps 3D : [Z-Anatomy](https://www.z-anatomy.com) (CC BY-SA 4.0), dérivé de BodyParts3D, © The Database Center for Life Science.
- Images d'anatomie : Wikimedia Commons, auteur et licence dans `datarun/ui/static/anatomie/images.json`.
- Photo aérienne : BD ORTHO © IGN, Licence Ouverte Etalab 2.0. Relief : Terrain Tiles (Mapzen). Sentiers : © les contributeurs d'OpenStreetMap (ODbL).
- Police : Inter (SIL OFL).

---

Rendez-vous au Markstein le 24 avril 2027, à 5 h du matin.

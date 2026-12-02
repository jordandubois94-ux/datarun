"""Catalogue anatomique de la page Santé : les structures qu'on peut viser sur le corps 3D.

Chaque structure = (nom français, type, zone de sante.ZONES, rôle en course, article Wikipédia EN pour l'image,
motif des maillages Z-Anatomy qui la composent). Le motif est testé sans le suffixe de côté (.l / .r).
Les maillages 3D sont fabriqués par tools/build_body.py, les images par tools/fetch_images.py.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

STATIC = Path(__file__).parent / "ui" / "static"

M, O, L = "Muscle", "Os", "Tendon / ligament"

# clé : (nom, type, zone, rôle, article, motif)
STRUCTURES: dict[str, tuple[str, str, str, str, str, str]] = {
    # --- cuisse
    "droit_femoral": ("Droit fémoral", M, "quadriceps", "Lève le genou et tend la jambe. Très sollicité en montée et en relance.", "Rectus femoris muscle", r"Rectus femoris muscle"),
    "vaste_lateral": ("Vaste latéral", M, "quadriceps", "Le plus gros frein de la descente : il amortit chaque pas en s'allongeant.", "Vastus lateralis muscle", r"Vastus lateralis muscle"),
    "vaste_medial": ("Vaste médial", M, "quadriceps", "Tend le genou et stabilise la rotule, surtout en descente.", "Vastus medialis muscle", r"Vastus medialis muscle"),
    "vaste_intermediaire": ("Vaste intermédiaire", M, "quadriceps", "Sous le droit fémoral : il participe à toute l'extension du genou.", "Vastus intermedius muscle", r"Vastus intermedius muscle"),
    "sartorius": ("Sartorius", M, "quadriceps", "Plie et ouvre la hanche : utile pour enjamber et changer d'appui.", "Sartorius muscle", r"Sartorius muscle"),
    "biceps_femoral": ("Biceps fémoral", M, "ischios", "Freine la jambe avant l'appui. Exposé quand tu cours vite.", "Biceps femoris muscle", r"(Long|Short) head of biceps femoris"),
    "semi_tendineux": ("Semi-tendineux", M, "ischios", "Plie le genou et tire la cuisse vers l'arrière.", "Semitendinosus muscle", r"Semitendinosus muscle"),
    "semi_membraneux": ("Semi-membraneux", M, "ischios", "Propulse et stabilise l'intérieur du genou.", "Semimembranosus muscle", r"Semimembranosus muscle"),
    "long_adducteur": ("Adducteurs", M, "adducteurs", "Ramènent la cuisse vers l'intérieur et te stabilisent en dévers.", "Adductor longus muscle", r"\(?Adductor (brevis|longus|minimus|magnus)\)?"),
    "gracile": ("Gracile", M, "adducteurs", "Long muscle de l'intérieur de la cuisse, il stabilise le genou.", "Gracilis muscle", r"Gracilis muscle"),
    "bandelette": ("Bandelette ilio-tibiale", L, "bandelette", "Bande fibreuse de la hanche au tibia. Elle irrite parfois le genou dans les longues descentes.", "Iliotibial tract", r"Iliotibial tract"),
    "femur": ("Fémur", O, "quadriceps", "L'os le plus long du corps : il transmet tout ton poids au genou.", "Femur", r"Femur"),
    # --- hanche, bassin
    "grand_fessier": ("Grand fessier", M, "fessier", "Le moteur de la montée : il étend la hanche à chaque poussée.", "Gluteus maximus", r"Gluteus maximus muscle"),
    "moyen_fessier": ("Moyen fessier", M, "fessier", "Garde le bassin horizontal quand tu es sur une jambe.", "Gluteus medius", r"Gluteus medius muscle"),
    "petit_fessier": ("Petit fessier", M, "fessier", "Sous le moyen fessier, il stabilise la hanche.", "Gluteus minimus", r"Gluteus minimus muscle"),
    "piriforme": ("Piriforme", M, "fessier", "Petit rotateur de la hanche, voisin du nerf sciatique.", "Piriformis muscle", r"Piriformis muscle|Superior gemellus muscle|Inferior gemellus muscle|Quadratus femoris muscle|Obturator internus"),
    "tfl": ("Tenseur du fascia lata", M, "hanche", "Tend la bandelette ilio-tibiale et aide à lever la cuisse.", "Tensor fasciae latae muscle", r"Tensor fasciae latae.*"),
    "psoas_iliaque": ("Psoas-iliaque", M, "hanche", "Lève le genou à chaque foulée. Très sollicité dans les montées raides.", "Iliopsoas", r"Iliacus muscle|Psoas major"),
    "os_coxal": ("Os du bassin", O, "hanche", "Relie la colonne aux jambes et encaisse les appuis.", "Hip bone", r"Hip bone"),
    "labrum": ("Capsule de la hanche", L, "hanche", "Enveloppe de ligaments qui tient la tête du fémur.", "Hip", r"Acetabular labrum|Articular capsule of hip joint|.*iliofemoral ligament|Ischiofemoral ligament"),
    "pectine": ("Pectiné", M, "aine", "Plie et ramène la cuisse. Il travaille à chaque changement d'appui.", "Pectineus muscle", r"Pectineus muscle|Obturator externus"),
    "ligament_inguinal": ("Ligament inguinal", L, "aine", "Marque le pli de l'aine, entre l'abdomen et la cuisse.", "Inguinal ligament", r"Inguinal ligament|Pubofemoral ligament"),
    # --- genou
    "rotule": ("Rotule", O, "genou", "Poulie du quadriceps : les contraintes montent en descente.", "Patella", r"Patella"),
    "menisques": ("Ménisques", L, "genou", "Deux coussins qui amortissent entre fémur et tibia.", "Meniscus (anatomy)", r"(Lateral|Medial) meniscus"),
    "ligaments_croises": ("Ligaments croisés", L, "genou", "Empêchent le tibia de glisser sous le fémur.", "Cruciate ligament", r"(Anterior|Posterior) cruciate ligament"),
    "ligaments_collateraux": ("Ligaments collatéraux", L, "genou", "Tiennent le genou sur les côtés, sur terrain instable.", "Fibular collateral ligament", r"Fibular collateral ligament|.*tibial collateral ligament"),
    "tendon_rotulien": ("Attaches de la rotule", L, "genou", "Tiennent la rotule dans son rail pendant que le quadriceps tire dessus.", "Patellar ligament", r"Patellar ligament|(Lateral|Medial) patellar retinaculum"),
    "poplite": ("Poplité", M, "genou", "Derrière le genou : il le déverrouille et le stabilise en descente.", "Popliteus muscle", r"Popliteus muscle"),
    # --- jambe
    "tibia_os": ("Tibia", O, "tibia", "Porte le poids du corps. Il n'aime pas les hausses brutales de volume.", "Tibia", r"Tibia"),
    "fibula": ("Fibula (péroné)", O, "tibia", "Os fin de l'extérieur de la jambe, il forme la malléole externe.", "Fibula", r"Fibula"),
    "tibial_anterieur": ("Tibial antérieur", M, "tibia", "Relève la pointe du pied et freine sa pose en descente.", "Tibialis anterior muscle", r"Tibialis anterior muscle"),
    "extenseurs_orteils": ("Extenseurs des orteils", M, "tibia", "Relèvent les orteils pour éviter racines et pierres.", "Extensor digitorum longus muscle", r"(Tendon of )?[Ee]xtensor digitorum longus|Extensor hallucis longus|Fibularis tertius muscle"),
    "gastrocnemien": ("Gastrocnémiens (jumeaux)", M, "mollet", "Le galbe du mollet : ils propulsent la foulée.", "Gastrocnemius muscle", r"(Lateral|Medial) head of gastrocnemius"),
    "soleaire": ("Soléaire", M, "mollet", "Sous les jumeaux : l'endurant du mollet, il travaille surtout genou fléchi en montée.", "Soleus muscle", r"Soleus muscle|Plantaris muscle"),
    "tibial_posterieur": ("Tibial postérieur", M, "mollet", "Soutient la voûte plantaire à chaque appui.", "Tibialis posterior muscle", r"Tibialis posterior muscle|Flexor digitorum longus|Flexor hallucis longus"),
    "fibulaires": ("Fibulaires (péroniers)", M, "cheville", "Protègent la cheville de l'entorse sur terrain technique.", "Peroneus longus", r"Fibularis (brevis|longus) muscle"),
    "achille": ("Tendon d'Achille", L, "achille", "Le ressort de la foulée. La montée raide et le tapis incliné le chargent beaucoup.", "Achilles tendon", r"Calcaneal tendon"),
    # --- pied
    "talus": ("Talus (astragale)", O, "cheville", "Charnière entre la jambe et le pied.", "Talus bone", r"Talus"),
    "ligaments_cheville": ("Ligaments de la cheville", L, "cheville", "Ceux qu'on étire dans une entorse.", "Anterior talofibular ligament", r".*(talofibular|calcaneofibular|tibiofibular|tibiotalar|tibiocalcaneal|tibionavicular) ligament|.*retinaculum of ankle|.*fibular retinaculum"),
    "calcaneus": ("Calcanéus (talon)", O, "talon", "Premier os touché quand tu poses le talon, point d'attache du tendon d'Achille.", "Calcaneus", r"Calcaneus"),
    "fascia_plantaire": ("Aponévrose plantaire", L, "talon", "Tend la voûte du pied comme la corde d'un arc.", "Plantar fascia", r"Plantar aponeurosis|Long plantar ligament"),
    "tarse": ("Os du milieu du pied", O, "pied", "Forment la voûte et s'adaptent au terrain.", "Tarsus (skeleton)", r"Cuboid bone|.*cuneiform bone|Navicular bone"),
    "metatarsiens": ("Métatarsiens", O, "pied", "Cinq os longs sous la poussée. Sensibles aux hausses de volume.", "Metatarsal bones", r".*metatarsal bone|Sesamoid bones of foot"),
    "orteils": ("Orteils", O, "pied", "Dernier contact avec le sol. Ils tapent dans la chaussure en descente.", "Phalanx bone", r".*phalanx of .* of foot"),
    "muscles_pied": ("Muscles du pied", M, "pied", "Petits muscles qui soutiennent la voûte et l'équilibre.", "Abductor hallucis muscle", r".*(of foot|hallucis brevis|digitorum brevis|adductor hallucis)|Abductor hallucis|Plantar interossei muscles|Quadratus plantae muscle"),
    # --- tronc
    "grand_droit": ("Grand droit (abdos)", M, "abdos", "Maintient le buste en montée et en descente.", "Rectus abdominis muscle", r"Rectus abdominis muscle|Linea alba|Pyramidalis muscle"),
    "oblique_externe": ("Oblique externe", M, "abdos", "Contrôle la rotation du buste à chaque foulée.", "Abdominal external oblique muscle", r"External abdominal oblique muscle"),
    "oblique_interne": ("Oblique interne et transverse", M, "abdos", "La ceinture profonde du gainage.", "Transverse abdominal muscle", r"Internal abdominal oblique muscle|Transversus abdominis muscle"),
    "vertebres_lombaires": ("Vertèbres lombaires", O, "lombaires", "Cinq vertèbres qui portent le buste et le sac.", "Lumbar vertebrae", r"Vertebra L\d|Sacrum|Coccyx"),
    "erecteurs": ("Érecteurs du rachis", M, "lombaires", "Te gardent droit pendant des heures. Ils fatiguent quand tu montes penché.", "Erector spinae muscles", r"Iliocostalis lumborum muscle|Multifidus lumborum muscle|Interspinales lumborum muscles|.*intertransversarii lumborum muscles"),
    "carre_lombes": ("Carré des lombes", M, "lombaires", "Relie le bassin aux côtes et stabilise les appuis sur une jambe.", "Quadratus lumborum muscle", r"Quadratus lumborum muscle"),
    "grand_dorsal": ("Grand dorsal", M, "dos", "Tire les bras vers l'arrière : c'est lui qui pousse sur les bâtons.", "Latissimus dorsi muscle", r"Latissimus dorsi muscle"),
    "trapeze": ("Trapèze", M, "dos", "Porte les épaules et le sac.", "Trapezius", r"(Ascending|Descending|Transverse) part of trapezius muscle"),
    "rhomboides": ("Rhomboïdes", M, "dos", "Resserrent les omoplates et ouvrent la cage thoracique.", "Rhomboid muscles", r"Rhomboid (major|minor) muscle|Serratus posterior (inferior|superior) muscle"),
    "long_dos": ("Muscles longs du dos", M, "dos", "Redressent la colonne sur toute sa hauteur.", "Longissimus", r"Longissimus thoracis muscle|Iliocostalis thoracis muscle|Spinalis thoracis muscle|Semispinalis thoracis muscle|Multifidus thoracis muscle|Rotatores|Interspinales thoracis muscles|Levatores .* costarum"),
    "vertebres_thoraciques": ("Vertèbres thoraciques", O, "dos", "Douze vertèbres reliées aux côtes.", "Thoracic vertebrae", r"Vertebra T\d+"),
    "omoplate": ("Omoplate (scapula)", O, "dos", "Glisse sur les côtes et suit les mouvements du bras.", "Scapula", r"Scapula"),
    "grand_pectoral": ("Grand pectoral", M, "poitrine", "Ramène le bras devant : balancier et bâtons.", "Pectoralis major", r"\(?(Abdominal part|Clavicular head|Sternocostal head) of pectoralis major muscle\)?|Pectoralis minor muscle|Subclavius muscle"),
    "dentele": ("Dentelé antérieur", M, "poitrine", "Plaque l'omoplate et aide à respirer fort.", "Serratus anterior muscle", r"Serratus anterior muscle"),
    "intercostaux": ("Muscles intercostaux", M, "poitrine", "Entre les côtes : ils ouvrent la cage à chaque inspiration.", "Intercostal muscles", r".*[Ii]ntercostal muscles|Transversus thoracis muscle"),
    "diaphragme": ("Diaphragme", M, "poitrine", "Le muscle principal de la respiration. Le point de côté est souvent ressenti dans cette région.", "Thoracic diaphragm", r"Diaphragm"),
    "cotes": ("Côtes", O, "poitrine", "Protègent le cœur et les poumons.", "Rib cage", r".*\brib"),
    "sternum": ("Sternum", O, "poitrine", "Ferme la cage thoracique devant.", "Sternum", r"Body of sternum|Manubrium of sternum|Xiphoid process"),
    # --- épaule, bras
    "deltoide": ("Deltoïde", M, "epaule", "Lève le bras et pilote le balancier.", "Deltoid muscle", r".*part of deltoid muscle"),
    "coiffe": ("Coiffe des rotateurs", M, "epaule", "Centre l'épaule, y compris quand tu plantes les bâtons.", "Rotator cuff", r"Infraspinatus muscle|Subscapularis muscle|Supraspinatus muscle|Teres (minor|major) muscle"),
    "clavicule": ("Clavicule", O, "epaule", "Relie le bras au tronc. Exposée en cas de chute sur l'épaule.", "Clavicle", r"Clavicle"),
    "biceps_brachial": ("Biceps brachial", M, "bras", "Garde le coude plié pendant la course.", "Biceps", r"(Long|Short) head of biceps brachii|Coracobrachialis muscle"),
    "brachial": ("Brachial", M, "bras", "Sous le biceps : le plus puissant fléchisseur du coude.", "Brachialis muscle", r"Brachialis muscle"),
    "triceps": ("Triceps brachial", M, "bras", "Tend le coude : il pousse sur les bâtons en montée.", "Triceps", r"(Lateral|Long|Medial) head of triceps brachii"),
    "humerus": ("Humérus", O, "bras", "L'os du bras, de l'épaule au coude.", "Humerus", r"Humerus"),
    "ulna": ("Ulna (cubitus)", O, "coude", "Sa pointe forme le coude.", "Ulna", r"Ulna"),
    "ancone": ("Anconé", M, "coude", "Petit muscle qui stabilise le coude.", "Anconeus muscle", r"Anconeus muscle"),
    "radius": ("Radius", O, "avant_bras", "Tourne autour de l'ulna quand tu pivotes la main.", "Radius (bone)", r"Radius"),
    "flechisseurs_ab": ("Fléchisseurs de l'avant-bras", M, "avant_bras", "Serrent la poignée des bâtons.", "Anterior compartment of the forearm", r"Flexor digitorum profundus|Flexor pollicis longus|Pronator quadratus|.*pronator teres|Flexor carpi radialis|.*flexor carpi ulnaris|.*flexor digitorum superficialis|Palmaris longus muscle"),
    "extenseurs_ab": ("Extenseurs de l'avant-bras", M, "avant_bras", "Redressent le poignet et stabilisent la prise.", "Posterior compartment of the forearm", r"Abductor pollicis longus|Extensor (indicis|pollicis brevis|pollicis longus|carpi radialis brevis|carpi radialis longus|digiti minimi|digitorum)|Supinator|Brachioradialis muscle|.*extensor carpi ulnaris"),
    "main_os": ("Os de la main", O, "main", "27 os : on tombe souvent dessus en descente.", "Hand", r".*(metacarpal bone|phalanx of .* of hand)|Capitate bone|Hamate bone|Lunate bone|Pisiform bone|Scaphoid bone|Trapezium bone|Trapezoid bone|Triquetrum bone"),
    "main_muscles": ("Muscles de la main", M, "main", "Tiennent bâtons, gourdes et gels.", "Intrinsic muscles of the hand", r".*(of hand|pollicis brevis|adductor pollicis)|Opponens pollicis muscle|Palmar interossei muscles|Palmar aponeurosis|.*retinaculum of wrist"),
    # --- cou, tête
    "sterno": ("Sterno-cléido-mastoïdien", M, "nuque", "Tourne et incline la tête.", "Sternocleidomastoid muscle", r"Sternocleidomastoid muscle|Scalenus .* muscle|Omohyoid muscle|Sternohyoid muscle|Sternothyroid muscle|Thyrohyoid muscle|Longus (capitis|colli) muscle|.*digastric muscle|Mylohyoid muscle|Stylohyoid muscle|Geniohyoid muscle"),
    "nuque_muscles": ("Muscles de la nuque", M, "nuque", "Retiennent la tête quand tu regardes tes pieds en descente.", "Splenius capitis muscle", r"Splenius .* muscle|Semispinalis .* muscle|Levator scapulae|Longissimus (capitis|colli) muscle|Iliocostalis colli muscle|Spinalis (capitis|colli) muscle|Multifidus colli muscle|Obliquus .* capitis muscle|Rectus posterior .* capitis muscle|Interspinales colli muscles"),
    "cervicales": ("Vertèbres cervicales", O, "nuque", "Sept vertèbres qui portent la tête.", "Cervical vertebrae", r"Atlas \(C1\)|Axis \(C2\)|Vertebra C\d|Hyoid bone|Thyroid cartilage|Cricoid cartilage"),
    "visage": ("Muscles du visage", M, "tete", "Relâche-les : un visage crispé consomme de l'énergie pour rien.", "Facial muscles", r"Frontalis muscle|Occipitalis muscle|Temporoparietalis muscle|Epicranial aponeurosis|Bucinator|Corrugator supercilii|Depressor .*|Levator (anguli oris|labii superioris|nasolabialis)|Mentalis muscle|Nasalis muscle|Orbicularis oris muscle|Orbital part of orbicularis oculi|Procerus muscle|Risorius muscle|Zygomaticus .* muscle|.*masseter|Temporalis muscle"),
    "crane": ("Crâne", O, "tete", "Protège le cerveau. Après un choc à la tête, on arrête la course.", "Skull", r"Frontal bone|Occipital bone|Parietal bone|Temporal bone|Sphenoid bone|Ethmoid bone|Zygomatic bone|Maxilla|Mandible|Nasal bone|Lacrimal bone|Palatine bone|Vomer|.*(molar tooth|canine|incisor|premolar tooth)|.*alar cartilage|.*nasal septal cartilage"),
}


@lru_cache(maxsize=1)
def images() -> dict:
    """Crédits et fichiers des images téléchargées (voir tools/fetch_images.py)."""
    p = STATIC / "anatomie" / "images.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def catalogue() -> dict:
    """Données envoyées au navigateur : fiche de chaque structure."""
    from datarun.sante import ZONES
    im = images()
    return {k: {"nom": v[0], "type": v[1], "zone": v[2], "zoneNom": ZONES[v[2]][0], "cote": ZONES[v[2]][1],
                "role": v[3], "img": im.get(k)} for k, v in STRUCTURES.items()}

"""Test de connexion Garmin Connect.

Premier lancement : demande ton email et ton mot de passe Garmin (et le code
de double authentification si tu l'as activée). Les jetons de connexion sont
ensuite enregistrés dans ~/.garminconnect : les lancements suivants se
connectent sans redemander le mot de passe. Le mot de passe, lui, n'est
jamais enregistré.
"""

from getpass import getpass
from pathlib import Path

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

DOSSIER_JETONS = str(Path.home() / ".garminconnect")


def connexion() -> Garmin:
    # 1) On essaie d'abord avec les jetons déjà enregistrés.
    if Path(DOSSIER_JETONS).exists():
        try:
            api = Garmin()
            api.login(DOSSIER_JETONS)
            return api
        except GarminConnectAuthenticationError:
            print("Jetons expirés, reconnexion nécessaire.")

    # 2) Sinon, connexion avec identifiants (une seule fois).
    email = input("Email Garmin : ").strip()
    mot_de_passe = getpass("Mot de passe Garmin (invisible à la saisie) : ")
    api = Garmin(
        email,
        mot_de_passe,
        prompt_mfa=lambda: input("Code de double authentification : ").strip(),
    )
    api.login(DOSSIER_JETONS)
    return api


def formater_allure(vitesse_ms: float | None) -> str:
    if not vitesse_ms:
        return "-"
    sec_par_km = 1000 / vitesse_ms
    return f"{int(sec_par_km // 60)}'{int(sec_par_km % 60):02d}\"/km"


def main() -> None:
    try:
        api = connexion()
    except GarminConnectTooManyRequestsError:
        print("Trop de tentatives : Garmin bloque temporairement. Réessaie dans 15-30 min.")
        return
    except (GarminConnectAuthenticationError, GarminConnectConnectionError) as e:
        print(f"Connexion impossible : {e}")
        return

    print(f"\nConnecté en tant que : {api.get_full_name()}\n")
    print("Tes 10 dernières activités :")
    for a in api.get_activities(0, 10):
        date = a.get("startTimeLocal", "")[:16]
        sport = a.get("activityType", {}).get("typeKey", "?")
        km = (a.get("distance") or 0) / 1000
        minutes = (a.get("duration") or 0) / 60
        fc = a.get("averageHR")
        print(
            f"  {date}  {sport:<18} {km:6.2f} km  {minutes:5.0f} min  "
            f"{formater_allure(a.get('averageSpeed')):>10}  "
            f"FC moy {int(fc) if fc else '-'}"
        )
    print(f"\nJetons enregistrés dans {DOSSIER_JETONS} : plus besoin du mot de passe.")


if __name__ == "__main__":
    main()

"""Partie A · FHIR : lire les exports du jour et en tirer des comptes rendus propres.

Lancer :  python a_fhir.py            (affiche le bilan des cinq jours et l'enregistre dans rendu/reponses.json)
Ce fichier n'utilise que la bibliothèque standard : il est aussi importé par le DAG de la partie B.
"""
import base64
import json
from datetime import date

from commun import DONNEES, JOURS, enregistrer

# A7 : deux paramètres de VOTRE fiche MISSION.md
TYPE_SUIVI = "18842-5"
SERVICE_SUIVI = "Urgences"

# ---------- petits outils ----------
def _ref_id(ref):
    """'Patient/P0084' -> 'P0084' ; 'DocumentReference/CR12345' -> 'CR12345'."""
    return ref.split("/")[-1] if ref else None


def _patient_id(r):
    return _ref_id((r.get("subject") or {}).get("reference"))


def _service(r):
    """Cherche le service dans context.practiceSetting (puis quelques emplacements de secours)."""
    ctx = r.get("context") or {}
    ps = ctx.get("practiceSetting") or {}
    for cod in ps.get("coding") or []:
        if cod.get("display"):
            return cod["display"]
    if ps.get("text"):
        return ps["text"]
    for cod in ps.get("coding") or []:
        if cod.get("code"):
            return cod["code"]
    cust = r.get("custodian") or {}
    return cust.get("display")


def _remplace(r):
    for rel in r.get("relatesTo") or []:
        if rel.get("code") == "replaces":
            return _ref_id((rel.get("target") or {}).get("reference"))
    return None


# ---------- A1 ----------
def charger_patients() -> dict:
    """Référentiel des patients : {"P0001": {"sexe": "F" ou "M", "naissance": date(1950, 3, 12)}, ...}."""
    patients = {}
    for ligne in (DONNEES / "referentiel" / "Patient.ndjson").read_text(encoding="utf-8").splitlines():
        if not ligne.strip():
            continue
        r = json.loads(ligne)
        g = (r.get("gender") or "").lower()
        sexe = "F" if g in ("female", "f") else "M" if g in ("male", "m") else None
        patients[r["id"]] = {"sexe": sexe, "naissance": date.fromisoformat(r["birthDate"][:10])}
    return patients


# ---------- A2 ----------
def texte_du_document(ressource: dict):
    """Le texte du compte rendu (pièce jointe en base64, encodée en UTF-8), ou None s'il n'y en a pas."""
    contenu = ressource.get("content") or []
    if not contenu:
        return None
    data = (contenu[0].get("attachment") or {}).get("data")
    if not data:
        return None
    try:
        texte = base64.b64decode(data).decode("utf-8")
    except Exception:
        return None
    return texte if texte.strip() else None


# ---------- A3 ----------
def age_a_la_date(naissance: date, jour: date) -> int:
    """Âge en années révolues à la date du document."""
    return jour.year - naissance.year - ((jour.month, jour.day) < (naissance.month, naissance.day))


# ---------- A4 ----------
def aplatir(ressource: dict, patients: dict) -> dict:
    """Une DocumentReference valide → un dictionnaire à plat, prêt à indexer.

    Clés attendues : id, patient_id, service, type_code, date, age, sexe, texte, remplace
    (remplace : identifiant du document remplacé, « CR12345 », ou None).
    """
    r = ressource
    pid = _patient_id(r)
    p = patients[pid]
    jour = date.fromisoformat(r["date"][:10])
    coding = ((r.get("type") or {}).get("coding") or [{}])[0]
    return {
        "id": r["id"],
        "patient_id": pid,
        "service": _service(r),
        "type_code": coding.get("code"),
        "date": jour.isoformat(),
        "age": age_a_la_date(p["naissance"], jour),
        "sexe": p["sexe"],
        "texte": texte_du_document(r),
        "remplace": _remplace(r),
    }


# ---------- A5 ----------
def lire_jour(jour: str, patients: dict = None) -> dict:
    """Lit donnees/export/<jour>/DocumentReference.ndjson et applique les règles R1 à R5 du sujet.

    Retourne {"jour", "documents": [...], "rejets": [{"ligne", "id", "motif"}], "compteurs": {...}}.
    Motifs de rejet : "json", "patient_inconnu", "texte_absent".
    """
    patients = patients or charger_patients()
    documents, rejets, vus = [], [], set()
    c = {"lignes": 0, "json": 0, "annules": 0, "patient_inconnu": 0, "texte_absent": 0, "doublons": 0,
         "valides": 0, "remplacements": 0}
    fichier = DONNEES / "export" / jour / "DocumentReference.ndjson"
    for n, ligne in enumerate(fichier.read_text(encoding="utf-8").splitlines(), start=1):
        if not ligne.strip():
            continue
        c["lignes"] += 1
        # R1 : JSON illisible
        try:
            r = json.loads(ligne)
        except json.JSONDecodeError:
            c["json"] += 1
            rejets.append({"ligne": n, "id": None, "motif": "json"})
            continue
        rid = r.get("id")
        # R2 : document annulé
        if r.get("status") == "entered-in-error":
            c["annules"] += 1
            continue
        # R3 : patient inconnu du référentiel
        if _patient_id(r) not in patients:
            c["patient_inconnu"] += 1
            rejets.append({"ligne": n, "id": rid, "motif": "patient_inconnu"})
            continue
        # R4 : pas de texte
        if texte_du_document(r) is None:
            c["texte_absent"] += 1
            rejets.append({"ligne": n, "id": rid, "motif": "texte_absent"})
            continue
        # R5 : doublon (même identifiant déjà vu ce jour-là)
        if rid in vus:
            c["doublons"] += 1
            continue
        vus.add(rid)
        doc = aplatir(r, patients)
        documents.append(doc)
        c["valides"] += 1
        if doc["remplace"]:
            c["remplacements"] += 1
    return {"jour": jour, "documents": documents, "rejets": rejets, "compteurs": c}


# ---------- A6 / A7 ----------
def bilan():
    """Enchaîne les cinq jours, applique les remplacements (R6) et enregistre les réponses de la partie A."""
    patients = charger_patients()
    base = {}                                    # les documents en vigueur, par identifiant
    reponses = {"jours": {}}
    print(f"{'jour':<12}{'lignes':>7}{'json':>6}{'annulés':>8}{'pat. inc.':>10}{'sans texte':>11}{'doublons':>9}"
          f"{'valides':>8}{'rempl.':>7}{'en vigueur':>11}")
    for jour in JOURS:
        resultat = lire_jour(jour, patients)
        for d in resultat["documents"]:
            base[d["id"]] = d
        for d in resultat["documents"]:
            if d["remplace"]:
                base.pop(d["remplace"], None)
        c = resultat["compteurs"]
        reponses["jours"][jour] = {**c, "en_vigueur": len(base)}
        print(f"{jour:<12}{c['lignes']:>7}{c['json']:>6}{c['annules']:>8}{c['patient_inconnu']:>10}"
              f"{c['texte_absent']:>11}{c['doublons']:>9}{c['valides']:>8}{c['remplacements']:>7}{len(base):>11}")
    finals = list(base.values())
    reponses["documents"] = len(finals)
    reponses["patients"] = len({d["patient_id"] for d in finals})
    reponses["age_moyen"] = round(sum(d["age"] for d in finals) / len(finals), 2)
    reponses["femmes"] = sum(d["sexe"] == "F" for d in finals)
    # A7
    reponses["documents_du_type"] = sum(d["type_code"] == TYPE_SUIVI for d in finals)
    ages_service = [d["age"] for d in finals if d["service"] == SERVICE_SUIVI]
    reponses["age_moyen_du_service"] = round(sum(ages_service) / len(ages_service), 2) if ages_service else None
    enregistrer("A", reponses)
    return finals


if __name__ == "__main__":
    bilan()

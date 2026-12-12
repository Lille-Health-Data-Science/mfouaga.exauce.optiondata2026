"""Partie D · EDS-NLP et cohorte : qui a vraiment la pathologie, et qui n'est pas codé ?

Lancer :  python d_cohorte.py
"""
import csv

from opensearchpy import helpers

from commun import DONNEES, INDEX_BRUT, REPRISE, client, enregistrer, lire_ndjson

SOURCE = "mes_donnees"        # mettre "reprise" si l'index brut vient de reprise/charger_reprise.py
# D1 : les paramètres de VOTRE fiche MISSION.md
PATHOLOGIE = "avc"
FORMES = ["accident vasculaire cérébral", "AVC", "infarctus cérébral"]
PREFIXES_CIM10 = ["I63", "I64"]
INDEX_FR = "cr_avc"
SERVICE = "Urgences"


def construire_nlp():
    """Le pipeline EDS-NLP : phrases, normalisation, repérage des formes, négation, famille, hypothèse."""
    import edsnlp
    import edsnlp.pipes as eds

    nlp = edsnlp.blank("eds")
    nlp.add_pipe(eds.sentences())
    nlp.add_pipe(eds.normalizer())
    nlp.add_pipe(eds.matcher(terms={PATHOLOGIE: FORMES}, attr="NORM"))
    nlp.add_pipe(eds.negation())
    nlp.add_pipe(eds.family())
    nlp.add_pipe(eds.hypothesis())
    return nlp


def statut(nlp, texte: str) -> str:
    """« affirme », « nie », « familial », « hypothese » ou « absent » (règle de priorité : voir le sujet)."""
    doc = nlp(texte or "")
    vus = set()
    for ent in doc.ents:
        if ent._.negation:
            vus.add("nie")
        elif ent._.family:
            vus.add("familial")
        elif ent._.hypothesis:
            vus.add("hypothese")
        else:
            vus.add("affirme")
    for s in ["affirme", "nie", "familial", "hypothese"]:
        if s in vus:
            return s
    return "absent"


def executer():
    os_ = client()
    documents = [h["_source"] for h in helpers.scan(os_, index=INDEX_BRUT, query={"query": {"match_all": {}}})]
    nlp = construire_nlp()
    statuts = {d["id"]: statut(nlp, d["texte"]) for d in documents}
    r = {"documents": len(documents)}
    r["statuts"] = {s: sum(v == s for v in statuts.values()) for s in ["affirme", "nie", "familial", "hypothese", "absent"]}

    # D4 : enrichir l'index, le statut devient un champ sur lequel on filtre
    helpers.bulk(os_, ({"_op_type": "update", "_index": INDEX_FR, "_id": i, "doc": {"statut": s}}
                       for i, s in statuts.items()), chunk_size=500)
    os_.indices.refresh(index=INDEX_FR)
    r["affirmes_service"] = os_.count(index=INDEX_FR, body={"query": {"bool": {"filter": [
        {"term": {"statut": "affirme"}}, {"term": {"service": SERVICE}}]}}})["count"]

    # D5 : évaluer contre les 40 comptes rendus relus par un médecin
    base = REPRISE if SOURCE == "reprise" else DONNEES
    nom = f"annotations_{PATHOLOGIE}.csv" if SOURCE == "reprise" else "annotations.csv"
    with open(base / nom, encoding="utf-8") as f:
        annotations = {l["id"]: l["pathologie_presente"] == "oui" for l in csv.DictReader(f, delimiter=";")}

    def prec_rappel(predit):
        ids = [i for i in annotations if i in statuts]
        vp = sum(predit(statuts[i]) and annotations[i] for i in ids)
        fp = sum(predit(statuts[i]) and not annotations[i] for i in ids)
        fn = sum((not predit(statuts[i])) and annotations[i] for i in ids)
        p = round(vp / (vp + fp), 3) if vp + fp else 0.0
        rr = round(vp / (vp + fn), 3) if vp + fn else 0.0
        return p, rr

    r["mot_cle_precision"], r["mot_cle_rappel"] = prec_rappel(lambda s: s != "absent")
    r["nlp_precision"], r["nlp_rappel"] = prec_rappel(lambda s: s == "affirme")
    # Pour la question D-1 : documents annotés mal classés
    r["faux_positifs_mot_cle"] = sorted(i for i in annotations if i in statuts
                                        and statuts[i] != "absent" and not annotations[i])
    r["erreurs_nlp"] = sorted(i for i in annotations if i in statuts
                              and (statuts[i] == "affirme") != annotations[i])

    # D6 : cohorte, patients avec au moins un compte rendu affirmé, et parmi eux ceux sans diagnostic codé
    conditions = lire_ndjson(base / "referentiel" / "Condition.ndjson")
    affirmes = {d["patient_id"] for d in documents if statuts[d["id"]] == "affirme"}
    codes = set()
    for c in conditions:
        verif = [x.get("code") for x in (c.get("verificationStatus") or {}).get("coding") or []]
        if "confirmed" not in verif:
            continue
        cim = [x.get("code") or "" for x in (c.get("code") or {}).get("coding") or []]
        if any(code.startswith(p) for code in cim for p in PREFIXES_CIM10):
            codes.add(((c.get("subject") or {}).get("reference") or "").split("/")[-1])
    non_codes = affirmes - codes
    r["patients_affirmes"] = len(affirmes)
    r["patients_non_codes"] = len(non_codes)
    r["taux_non_codes"] = round(len(non_codes) / len(affirmes), 3) if affirmes else 0.0
    enregistrer("D", r)


if __name__ == "__main__":
    executer()

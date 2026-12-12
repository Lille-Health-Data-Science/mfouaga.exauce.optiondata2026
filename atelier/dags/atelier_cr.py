"""Partie B · Airflow : le flux quotidien des comptes rendus.

extraire (partie A) → valider (porte qualité) → indexer (OpenSearch, rejouable) → controler (journal)
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pendulum
from airflow.sdk import dag, task
from airflow.timetables.trigger import CronTriggerTimetable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a_fhir                                                                    # noqa: E402
from commun import (INDEX_BRUT, JOURS, MAPPING_BRUT, RENDU, REPRISE, SERVICES, TRAVAIL,    # noqa: E402
                    client, ecrire_ndjson, lire_ndjson)

PARIS = "Europe/Paris"
SOURCE = "mes_donnees"       # mettre "reprise" si votre partie A ne fonctionne pas (voir SUJET.md)
SEUIL_REJETS = 0.25          # B1 : le seuil de votre fiche de mission


def jour_traite(logical_date) -> str:
    """Le jour d'export traité par une exécution, au format AAAA-MM-JJ (heure de Paris)."""
    # Convention « jour » : l'exécution de 21 h 45 traite l'export du jour même (heure de Paris)
    return pendulum.instance(logical_date).in_timezone(PARIS).format("YYYY-MM-DD")


def alerter(context):
    """Appelée quand une tâche échoue définitivement (après ses retries)."""
    ti = context["ti"]
    message = f"ALERTE {datetime.now():%Y-%m-%d %H:%M:%S} · {ti.dag_id}.{ti.task_id} : {context.get('exception')}"
    print(message)
    RENDU.mkdir(parents=True, exist_ok=True)
    with open(RENDU / "alertes.log", "a", encoding="utf-8") as f:
        f.write(message + "\n")


# B3
@dag(dag_id="atelier_cr",
     schedule=CronTriggerTimetable("45 21 * * *", timezone=PARIS),     # tous les jours à 21 h 45, heure de Paris
     start_date=pendulum.datetime(2026, 11, 30, tz=PARIS),
     end_date=pendulum.datetime(2026, 12, 4, 23, 59, tz=PARIS),         # exactement les cinq exports
     catchup=True,                                                       # rattrape les exécutions passées
     max_active_runs=1,                                                  # une seule exécution à la fois
     default_args={"retries": 2, "retry_delay": timedelta(seconds=20), "on_failure_callback": alerter},
     tags=["atelier"])
def atelier_cr():

    @task
    def extraire(logical_date=None) -> str:
        jour = jour_traite(logical_date)
        if SOURCE == "reprise":
            resultat = json.loads((REPRISE / "jours" / f"{jour}.json").read_text(encoding="utf-8"))
        else:
            resultat = a_fhir.lire_jour(jour)
        ecrire_ndjson(TRAVAIL / jour / "documents.ndjson", resultat["documents"])
        ecrire_ndjson(TRAVAIL / jour / "rejets.ndjson", resultat["rejets"])
        (TRAVAIL / jour / "compteurs.json").write_text(json.dumps(resultat["compteurs"]))
        print(jour, resultat["compteurs"])
        return jour

    @task
    def valider(jour: str) -> str:
        import pandas as pd
        import pandera.pandas as pa

        c = json.loads((TRAVAIL / jour / "compteurs.json").read_text())
        df = pd.DataFrame(lire_ndjson(TRAVAIL / jour / "documents.ndjson"))
        rejets = c["json"] + c["patient_inconnu"] + c["texte_absent"]
        part = rejets / c["lignes"] if c["lignes"] else 0
        print(f"{jour} : {rejets} rejets sur {c['lignes']} lignes ({part:.1%}), seuil {SEUIL_REJETS:.0%}")
        if part > SEUIL_REJETS:
            raise ValueError(f"Porte qualité : {part:.1%} de rejets le {jour} (seuil {SEUIL_REJETS:.0%})")
        if df.empty:
            raise ValueError(f"Aucun document valide le {jour}")
        schema = pa.DataFrameSchema({
            "id": pa.Column(str, unique=True),
            "patient_id": pa.Column(str, pa.Check.str_matches(r"^P\d{4}$")),
            "service": pa.Column(str, pa.Check.isin(SERVICES)),
            "date": pa.Column(str, pa.Check.eq(jour)),
            "age": pa.Column(int, pa.Check.in_range(0, 120)),
            "sexe": pa.Column(str, pa.Check.isin(["F", "M"])),
            "texte": pa.Column(str, pa.Check(lambda s: s.str.strip().str.len() > 0, error="texte vide")),
        })
        schema.validate(df, lazy=True)
        return jour

    @task
    def indexer(jour: str) -> str:
        from opensearchpy import helpers

        os_ = client()
        if not os_.indices.exists(index=INDEX_BRUT):
            os_.indices.create(index=INDEX_BRUT, body=MAPPING_BRUT)
        documents = lire_ndjson(TRAVAIL / jour / "documents.ndjson")
        remplaces = set()
        for fichier in sorted(TRAVAIL.glob("*/documents.ndjson")):
            for d in lire_ndjson(fichier):
                if d["remplace"]:
                    remplaces.add(d["remplace"])
        actions = [{"_index": INDEX_BRUT, "_id": d["id"], "_source": d}
                   for d in documents if d["id"] not in remplaces]
        ok, _ = helpers.bulk(os_, actions, chunk_size=500)
        retires = 0
        for rid in remplaces:
            r = os_.delete(index=INDEX_BRUT, id=rid, ignore=[404])
            retires += r.get("result") == "deleted"
        os_.indices.refresh(index=INDEX_BRUT)
        print(f"{jour} : {ok} documents indexés, {retires} remplacés retirés")
        return jour

    @task
    def controler(jour: str, ti=None, run_id=None):
        os_ = client()
        os_.indices.refresh(index=INDEX_BRUT)
        total = os_.count(index=INDEX_BRUT)["count"]
        ids, remplaces = set(), set()
        for fichier in sorted(TRAVAIL.glob("*/documents.ndjson")):
            for d in lire_ndjson(fichier):
                ids.add(d["id"])
                if d["remplace"]:
                    remplaces.add(d["remplace"])
        attendu = len(ids - remplaces)
        c = json.loads((TRAVAIL / jour / "compteurs.json").read_text())
        ligne = {"jour": jour, "run_id": run_id, "essai": ti.try_number, "source": SOURCE,
                 "lignes": c["lignes"], "valides": c["valides"], "remplacements": c["remplacements"],
                 "total_index": total, "attendu": attendu, "ecrit_le": datetime.now().isoformat(timespec="seconds")}
        RENDU.mkdir(parents=True, exist_ok=True)
        with open(RENDU / "controles.ndjson", "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        print(ligne)
        if total != attendu:
            raise ValueError(f"Contrôle en échec le {jour} : {total} documents dans l'index, {attendu} attendus")

    controler(indexer(valider(extraire())))


le_dag = atelier_cr()

if __name__ == "__main__":
    EXECUTIONS = [pendulum.datetime(2026, 11, 30, 21, 45, tz=PARIS),     # B6
                  pendulum.datetime(2026, 12, 1, 21, 45, tz=PARIS),
                  pendulum.datetime(2026, 12, 2, 21, 45, tz=PARIS),
                  pendulum.datetime(2026, 12, 3, 21, 45, tz=PARIS),
                  pendulum.datetime(2026, 12, 4, 21, 45, tz=PARIS)]
    for quand in EXECUTIONS:
        if not sys.argv[1:] or quand.format("YYYY-MM-DD") in sys.argv[1:]:
            le_dag.test(logical_date=quand)

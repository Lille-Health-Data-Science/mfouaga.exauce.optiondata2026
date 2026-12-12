# Réponses rédigées · mfouaga.exauce

Répondez sous chaque question, en quelques lignes. Ne modifiez pas les titres.

## A-1 · Recherche FHIR

Écrivez la requête de recherche FHIR (la ligne `GET ...`) qui renverrait, sur un serveur FHIR R4, les
DocumentReference du patient **P0084**, de type LOINC **18842-5**
(Lettre de sortie), datés du **2026-12-03** ou après, du plus récent au plus ancien,
par pages de 20.

Réponse : GET [base]/DocumentReference?subject=Patient/P0084&type=http://loinc.org|18842-5&date=ge2026-12-03&_sort=-date&_count=20

`subject` cible le patient (équivalent : `patient=P0084`) ; `type` est un token `système|code` (LOINC 18842-5,
lettre de sortie) ; `date=ge2026-12-03` = à partir du 3 décembre inclus ; `_sort=-date` = du plus récent au plus
ancien ; `_count=20` = pages de 20, les pages suivantes étant données par le lien `next` du Bundle renvoyé.

## A-2 · Deux documents de vos exports

Que deviennent les documents **CR71899** et **CR20839** dans votre traitement, et pourquoi ?
Citez pour chacun la règle du sujet (R1 à R6) et ce que vous avez observé dans la ressource.

Réponse :

- **CR20839 :** Ce document est remplacé par le document **CR33621** dans l'export du 30/11/2026. La ressource
  CR33621 contient `relatesTo` avec le code `replaces` et la référence `DocumentReference/CR20839`. Selon la règle
  **R6**, CR33621 est un document valide et CR20839 sort des comptes rendus en vigueur.

- **CR71899 :** Ce document est conservé dans les documents en vigueur. Il apparaît dans l'export du 03/12/2026
  avec le statut `current`, le `docStatus` `final`, un patient connu du référentiel (P9879) et une pièce jointe
  contenant le texte du compte rendu. Il passe donc les règles **R1 à R5**, et aucun document ultérieur ne le
  remplace (R6).

## B-1 · Prévoir les exécutions

Votre DAG vient d'être créé, il est en pause. Vous l'activez le **jeudi 3 décembre 2026 à 10 h 00**
(heure de Paris). Quelles exécutions le scheduler lance-t-il aussitôt ? Donnez leur `logical_date` et le jour d'export
que chacune traite. Quand aura lieu l'exécution suivante ?

Réponse : 

Le DAG est planifié tous les jours à 21 h 45, heure de Paris (CronTriggerTimetable), avec start_date le
30/11/2026, catchup=True et max_active_runs=1. Activé le jeudi 3 décembre à 10 h, le scheduler lance aussitôt,
une par une, les exécutions dont l'heure est déjà passée :
- logical_date 2026-11-30 21:45 (Paris) → export du 30/11 ;
- logical_date 2026-12-01 21:45 → export du 01/12 ;
- logical_date 2026-12-02 21:45 → export du 02/12.
Avec CronTriggerTimetable (Airflow 3), la logical_date est l'heure de déclenchement, et la convention « jour »
de ma fiche fait traiter l'export de cette même date. L'exécution suivante aura lieu le jeudi 3 décembre à
21 h 45 (export du 03/12), puis la dernière le vendredi 4 décembre à 21 h 45 (end_date).

## B-2 · Rejouer un jour

Vous avez rejoué l'export du **jeudi 3 décembre** après les cinq jours. Qu'est-ce qui aurait pu changer
dans l'index, et comment votre tâche `indexer` l'évite-t-elle ? Pourquoi les exécutions ne doivent-elles pas tourner
en parallèle ?

Réponse :

Rejouer le 3 décembre après les cinq jours pourrait créer des doublons dans l'index et surtout réintroduire un
compte rendu du 3 décembre qui a été remplacé depuis par un document du 4 (R6) : l'index ne correspondrait plus
aux documents en vigueur. La tâche `indexer` est idempotente : chaque document est indexé avec son identifiant
FHIR comme `_id`, donc le réindexer écrase la même entrée au lieu d'en ajouter une ; elle ne réindexe pas un
document qu'un autre a remplacé (elle relit tous les remplacements connus dans travail/) et supprime les
documents remplacés. Le total de l'index ne change donc pas après le rejeu : dans controles.ndjson, 427 documents sont indexés après l'exécution du 4 décembre, et toujours 427 après le rejeu du 3 décembre (essai 2), égal à l'attendu.
Les exécutions ne doivent pas tourner en parallèle (max_active_runs=1) car l'ordre des jours compte : un
remplacement du jour J+1 doit s'appliquer après l'indexation du jour J ; en parallèle, un document remplacé
pourrait être réécrit après son remplaçant, et deux exécutions écriraient en même temps dans le même index.



## C-1 · Lire les résultats

(a) Votre analyseur `fr_medical` transforme « L'exacerbation de la bronchopneumopathie a été traitée » en une liste de termes (clé `analyse` de
`rendu/reponses.json`). Expliquez ce qui est arrivé à chaque mot, filtre par filtre.
(b) Expliquez l'écart entre `q4_brut` et `q4_fr`, puis pourquoi `q1` est plus grand que `q2`.

Réponse :

(a) L'analyseur `fr_medical` donne : ['exacerb', 'bronchopneumopath', 'a', 'ete', 'trait'].
- Découpage standard : « L'exacerbation », « de », « la », « bronchopneumopathie », « a », « été », « traitée ».
- Élision : l'article « L' » est retiré de « L'exacerbation ».
- Minuscules : tous les mots passent en minuscules.
- Mots vides français : « de » et « la » sont supprimés ; « a » et « été » sont conservés car ils ne figurent
  pas dans la liste `_french_` utilisée.
- asciifolding : les accents disparaissent (« été » → « ete », « traitée » → « traitee »).
- Racinisation light_french : « exacerbation » → « exacerb », « bronchopneumopathie » → « bronchopneumopath »,
  « traitee » → « trait » (suppression des suffixes et de la marque du féminin/participe).

(b) q4_brut = 20 contre q4_fr = 221 : sur `cr_brut`, l'analyseur standard ne retrouve que les comptes rendus
contenant littéralement le sigle « AVC ». Sur `cr_avc`, l'analyseur de recherche applique la ligne de synonymes :
« AVC » est développé en « accident vasculaire cérébral » et « infarctus cérébral » (voir `analyse_recherche`),
et la racinisation et la suppression des accents rapprochent les variantes. Le rappel passe ainsi de 20 à 221
documents (autant que q5_total : sur mon index, le sigle et la forme longue retrouvent les mêmes documents).
q1 = 157 est plus grand que q2 = 47 car `match` combine les mots par un OU : un seul des mots « accident »,
« vasculaire » ou « cérébral » suffit, n'importe où dans le texte. `match_phrase` exige l'expression exacte,
les trois mots consécutifs et dans l'ordre. Tout document de q2 est donc aussi dans q1, mais pas l'inverse.


## D-1 · Regard critique

(a) Donnez l'identifiant d'un compte rendu de votre corpus que la recherche par mot-clé compte à tort, et recopiez la
phrase en cause. (b) Donnez-en un que EDS-NLP classe mal, si vous en trouvez un, et dites pourquoi.
(c) En cinq lignes : que vérifieriez-vous avant d'utiliser cette cohorte dans une étude, et quelles précautions
imposeraient des données de santé réelles ?

Réponse :

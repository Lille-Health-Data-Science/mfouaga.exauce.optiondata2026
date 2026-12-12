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

## B-2 · Rejouer un jour

Vous avez rejoué l'export du **jeudi 3 décembre** après les cinq jours. Qu'est-ce qui aurait pu changer
dans l'index, et comment votre tâche `indexer` l'évite-t-elle ? Pourquoi les exécutions ne doivent-elles pas tourner
en parallèle ?

Réponse :

## C-1 · Lire les résultats

(a) Votre analyseur `fr_medical` transforme « L'exacerbation de la bronchopneumopathie a été traitée » en une liste de termes (clé `analyse` de
`rendu/reponses.json`). Expliquez ce qui est arrivé à chaque mot, filtre par filtre.
(b) Expliquez l'écart entre `q4_brut` et `q4_fr`, puis pourquoi `q1` est plus grand que `q2`.

Réponse :

## D-1 · Regard critique

(a) Donnez l'identifiant d'un compte rendu de votre corpus que la recherche par mot-clé compte à tort, et recopiez la
phrase en cause. (b) Donnez-en un que EDS-NLP classe mal, si vous en trouvez un, et dites pourquoi.
(c) En cinq lignes : que vérifieriez-vous avant d'utiliser cette cohorte dans une étude, et quelles précautions
imposeraient des données de santé réelles ?

Réponse :

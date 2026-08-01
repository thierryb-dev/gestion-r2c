# ADR-001 — Architecture modulaire incrémentale

## Statut
Accepté.

## Contexte
L'application possède des fichiers centraux volumineux. Un découpage brutal ferait courir un risque élevé de régression.

## Décision
Adopter des couches additives (`domain`, `selectors`, `services`, `application`) et migrer fonctionnalité par fonctionnalité sous couverture de tests.

## Conséquences
- Les routes publiques restent stables.
- Les migrations de base ne sont pas affectées par cette phase.
- Une coexistence temporaire entre ancien et nouveau code est admise.
- Toute nouvelle logique métier doit être placée dans la couche adaptée.

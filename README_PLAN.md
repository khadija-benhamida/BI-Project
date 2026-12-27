# FraudWatch — plan et journal du projet BI

**Objectif.** Analyser les tentatives de paiement, les fraudes confirmées et les alertes sur 2024–2025. Une ligne représente une tentative d’autorisation, même refusée. Les données bancaires sont synthétiques.

À chaque étape, compléter ce journal avec les entrées, la transformation, les sorties, les contrôles exécutés et les limites observées. Les extraits courts illustrent la logique. Les liens donnent le code complet.

| Étapes | Entrée → sortie | État |
|---|---|---|
| 00 | Sources publiques → `data/reference/` | Référentiels existants réutilisés |
| 01–02 | Référentiels → données brutes → profil qualité | Exécuté |
| 03–05 | Brut → normalisation → fichiers propres et exclusions | Exécuté |
| 06 | Données propres + alertes → transactions enrichies | Exécuté |
| 07 | Parquet + référentiels → étoile DuckDB | Validé sur le volume complet |
| 08 | Étoile → CSV Tableau | Exporté et contrôlé |
| 09 | Brut → exclusions → étoile → CSV Tableau | Validé sur le volume complet |

## 00 — Préparer les référentiels

[00_fetch_reference.py](src/00_fetch_reference.py) prépare les [sources de référence](data/reference/SOURCES.csv). Les communes, revenus et populations servent à la simulation. Les codes MCC décrivent les activités commerciales. Le calendrier français enrichit la dimension date. Les correspondances de pays et de canaux sont dans [config](config/).

```sql
SELECT country_code, zone FROM dim_country ORDER BY country_code;
```

## 01 — Générer les sources bancaires

[01_generate_raw.py](src/01_generate_raw.py) utilise la graine 20261210. Deux simulations successives ajustent les tentatives de fraude selon les refus observés. Le générateur introduit aussi des défauts à nettoyer. Les fichiers bruts sont conservés en lecture seule avec leurs empreintes.

| Source dans `data/raw/` | Une ligne représente | Lien principal |
|---|---|---|
| `customers_raw.csv` | Un enregistrement client | `customer_id` |
| `cards_raw.csv` | Une carte | `card_id` → client |
| `merchants_raw.csv` | Un commerçant ou distributeur | `merchant_id` |
| `transactions_raw.csv` | Une tentative ou sa copie | `transaction_id` |
| `fraud_confirmations.csv` | Une confirmation ou sa copie | `transaction_id` |
| `alerts_raw.json` | Une alerte | `transaction_id` |

**Limite de la simulation.** Le rapport local de calibration (`data/_generator/calibration_report.csv`, créé par l’étape 01) indique 51 contrôles OK, 22 avertissements, 5 écarts hors tolérance et 1 information. Les écarts touchent les commandes à distance, l’authentification 3DS et certains secteurs. Ne pas généraliser ces taux au marché réel. Les données de correction de `data/_generator/` ne servent jamais d’entrée au nettoyage.

## 02 — Mesurer avant de corriger

[02_profile_raw.py](src/02_profile_raw.py) mesure les doublons, valeurs absentes, dates et montants invalides et variantes d’écriture. Comparer les [indicateurs avant](docs/02_deliverables/quality/indicators_before.csv) et [après](docs/02_deliverables/quality/indicators_after.csv).

```sql
SELECT count(*) AS lignes, count(DISTINCT transaction_id) AS identifiants
FROM fact_transaction;
```

La différence mesure les copies supplémentaires lorsque les identifiants sont renseignés. On réutilise ce contrôle après modélisation.

## 03 — Lire les valeurs et repérer les copies

[03_clean.py](src/03_clean.py) produit `data/staging/03_*.parquet`. On garde le texte original des montants et des dates pour expliquer les corrections. On corrige 1 982 signes d’achat et on numérote les copies avant toute exclusion. Les noms, adresses et numéros de carte ne passent pas dans ces fichiers.

```sql
row_number() OVER (PARTITION BY transaction_id ORDER BY source_row) AS copy_no
```

La première occurrence reçoit 1. Les suivantes restent traçables jusqu’à l’étape 05.

## 04 — Harmoniser les catégories

[04_conform.py](src/04_conform.py) utilise [map_channel.csv](config/map_channel.csv) et [map_country.csv](config/map_country.csv). Par exemple, `chip` devient `proximity_chip`. Le pays du commerçant peut compléter un pays absent. Les indicateurs de correction permettent de mesurer les réparations.

```sql
coalesce(mk.country_code, m.country_code, 'UNKNOWN') AS country_code
```

## 05 — Séparer les lignes exploitables

[05_quarantine.py](src/05_quarantine.py) écrit les copies dans `data/rejects/` et les lignes impossibles à réparer dans `data/quarantine/`. Les fichiers `05_*.parquet` alimentent la suite.

| Décision | Transactions |
|---|---:|
| Lues | 2 470 823 |
| Copies retirées | −19 609 |
| Montant absent ou aberrant | −3 431 |
| Date impossible ou postérieure à l’extraction | −1 957 |
| Conservées | **2 445 826** |

Le [rapprochement comptable](docs/02_deliverables/quality/cleaning_reconciliation.csv) explique les corrections et exclusions au centime. Écart inexpliqué de 0 ligne et 0,00 €. Un commerçant inconnu reste analysable.

## 06 — Associer les fraudes et les alertes

[06_join_labels.py](src/06_join_labels.py) relie chaque transaction à sa carte et à son client, puis remplace leurs identifiants par des pseudonymes. La clé privée reste hors du dépôt. Les sorties sont `06_transactions`, `06_customers` et `06_cards` au format Parquet.

```sql
LEFT JOIN disputes d ON d.transaction_id = f.transaction_id
LEFT JOIN alerts a ON a.transaction_id = f.transaction_id
```

Les jointures externes préservent les opérations sans signalement. Une alerte exprime un soupçon. Une confirmation établit `is_fraud`. Un dossier peut couvrir plusieurs transactions. Compter les dossiers avec `count(DISTINCT fraud_case_id)`.

On calcule aussi la tranche d’âge à la date de l’opération, l’activité des 24 heures précédentes, le premier passage chez un commerçant et le rapport au montant habituel.

## 07 — Construire le modèle dimensionnel

[07_build_star.py](src/07_build_star.py) charge les Parquet de `data/staging/`. Si les étapes 01 à 06 n’ont pas été lancées, il lit les données propres téléchargées dans `data/clean/`. Ouvrir le [schéma en étoile](docs/02_deliverables/schema_etoile.svg). La base est créée localement dans `data/delivery/fraudwatch.duckdb`.

### 7.1 — Dimensions et clés

[01_create_dimensions.sql](sql/01_create_dimensions.sql) impose une clé primaire technique et une contrainte d’unicité sur la clé métier. Le couple canal et authentification est indivisible.

| Dimension | Source | Clé métier | Lignes |
|---|---|---|---:|
| dim_customer | 06_customers | customer_pseudo_id | 6 000 |
| dim_card | 06_cards | card_pseudo_id | 10 331 |
| dim_merchant | 05_merchants + UNKNOWN | merchant_id | 5 059 |
| dim_country | ref_country.csv | country_code | 28 |
| dim_date | Calendrier et jours fériés | full_date | 731 |
| dim_channel | 06_transactions | channel + auth_mode | 10 |

```sql
customer_key BIGINT PRIMARY KEY,
customer_pseudo_id VARCHAR NOT NULL UNIQUE
```

Une clé technique unique ne suffit pas à empêcher deux lignes pour un même client. La seconde contrainte évite qu’une jointure double ses montants. Les clés numérotées sont recalculées avec les faits lors d’une reconstruction complète.

### 7.2 — Faits, cardinalités et mesures

[02_create_fact.sql](sql/02_create_fact.sql) crée `fact_transaction`. La PK `transaction_id` fixe le grain. Chaque dimension peut apparaître dans 0 à N faits. Chaque fait doit retrouver exactement une ligne dans chacune des six dimensions.

```sql
customer_key BIGINT NOT NULL REFERENCES dim_customer(customer_key)
```

L’étoile permet un accès direct aux six axes et simplifie les jointures du fichier Tableau. Le coût est la répétition de certains libellés, par exemple la zone dans plusieurs pays. On conserve les dimensions carte et client séparées et reliées directement au fait.

| Classe | Exemple | Agrégation |
|---|---|---|
| Additive | `fraud_loss_eur` | Somme des montants frauduleux acceptés |
| Semi-additive | `balance_before_eur` | Ne pas sommer dans le temps. Deux soldes successifs de 1 000 € et 800 € ne représentent pas 1 800 € disponibles. |
| Non additive | `rule_score` | Analyser la distribution ou la moyenne sur les valeurs renseignées |

### 7.3 — Prouver la conservation du grain

[03_check_star.sql](sql/03_check_star.sql) compare la source, les faits et les faits joints aux six dimensions. Les trois résultats donnent **2 445 826 lignes, 2 445 826 identifiants distincts et 105 160 176,32 €**. Aucune correspondance manquante. En cas d’échec, `ROLLBACK` restaure les tables précédentes. Les 43 tests du projet ont réussi à ce stade.

## 08 — Livrer les transactions à Tableau

[08_delivery_file.py](src/08_delivery_file.py) ouvre DuckDB en lecture seule. La [requête de livraison](sql/04_delivery.sql) assemble les six dimensions et les faits. Chaque ligne conserve le même identifiant de tentative. Tableau peut donc lire une seule table sans reproduire les jointures.

| Phase | Ce que fait le code | Pourquoi |
|---|---|---|
| 8.1 Sélection | Projeter les 48 champs du [contrat](config/delivery_contract.csv) dans l’ordre prévu | Conserver les noms et types utilisés par le classeur |
| 8.2 Confidentialité | Exclure les clés techniques et les pseudonymes client et carte | Limiter les données de la livraison |
| 8.3 Formats | Convertir les booléens en 0/1, les scores en décimaux à 4 chiffres après la virgule, les montants à 2 | Reproduire les formats de l’échantillon |
| 8.4 Validation | Vérifier le contrat puis écrire dans un répertoire temporaire | Préserver le fichier précédent en cas d’erreur |
| 8.5 Publication locale | Relire le CSV, contrôler l’en-tête et les totaux, puis remplacer le fichier cible | Vérifier la sortie réellement écrite |

Exemple de règle métier pour un commerçant inconnu. Un paiement internet ou une commande à distance peut avoir un secteur inconnu. Pour un retrait, le secteur en ligne est sans objet.

```sql
CASE WHEN ch.channel IN ('internet','moto') THEN m.online_sector
     ELSE 'NOT_APPLICABLE' END AS online_sector
```

Le [validateur](src/fraudwatch/contract.py) contrôle la structure, les valeurs manquantes ou interdites, l’unicité, les motifs de données personnelles, les signes, les montants de fraude, les confirmations, les alertes et les dates.

| Contrôle sur le volume complet | Résultat |
|---|---:|
| Contrôles du contrat | 10 sur 10 |
| Lignes hors en-tête | 2 445 826 |
| Somme de amount_eur | 105 160 176,32 € |
| Somme de fraud_loss_eur | 59 530,42 € |
| Comparaison ponctuelle avec les 49 980 lignes de l’échantillon, sur les 48 champs par transaction_id | 0 différence |

**Dans Tableau**, ouvrir `data/delivery/fact_delivery.csv` (créé localement par l’étape 08) comme fichier texte UTF-8 séparé par des virgules. Choisir la région anglais (États-Unis) pour le point décimal. Vérifier les dates et utiliser un extrait. Les indicateurs et les composantes de calendrier servant de filtres sont des dimensions. Le [fichier échantillon](data/sample/README.md) surreprésente les fraudes, donc calculer les taux sur le fichier complet.

## 09 — Réconciliation finale

[09_reconcile.py](src/09_reconcile.py) relit les fichiers sur disque et ouvre la base en lecture seule. Le [rapport final](docs/02_deliverables/quality/final_reconciliation.csv) donne le détail par motif. La dernière ligne, `gap`, doit contenir trois zéros. Un écart fait échouer le pipeline.

### 9.1 — Retrouver chaque ligne brute

Avant le dédoublonnage, plusieurs lignes peuvent avoir le même `transaction_id`. On utilise leur position `source_row` pour vérifier que chacune apparaît exactement une fois parmi les lignes propres, les copies rejetées ou les lignes en quarantaine. On retrouve son identifiant et son montant, en tenant compte des achats dont le signe a été corrigé.

| Mouvement | Lignes | Montant en euros |
|---|---:|---:|
| Brut | 2 470 823 | 253 392 111,16 |
| Correction des signes sur les achats conservés | 0 | +149 214,94 |
| Copies rejetées | −19 609 | −2 323 775,06 |
| Quarantaine | −5 388 | −146 057 374,72 |
| **Livraison attendue** | **2 445 826** | **105 160 176,32** |

Les 2 451 montants absents comptent dans les lignes en quarantaine. Leur valeur est inconnue. La somme ne porte que sur les montants lisibles.

### 9.2 — Suivre les transactions jusqu’à Tableau

Après nettoyage, `transaction_id` devient unique. Une jointure complète détecte les identifiants absents de chaque côté. Le prédicat `IS DISTINCT FROM` détecte aussi un passage de NULL à une valeur.

```sql
SELECT count(*) FROM clean a FULL JOIN enriched b USING (transaction_id)
WHERE a.transaction_id IS NULL OR b.transaction_id IS NULL
   OR a.amount_eur IS DISTINCT FROM b.amount_eur;
```

| Point de contrôle | Comparaison avec le point précédent | Anomalies |
|---|---|---:|
| clean | Résultat attendu après exclusions et corrections | 0 |
| enriched | Identifiants et montants après enrichissement | 0 |
| fact_transaction | Identifiants, montants, fraude, alerte, réponse, type et dossier | 0 |
| projected | Identifiants et montants après les six jointures | 0 |
| delivered | Les 48 champs du CSV relu avec les types du contrat, identifiant compris | 0 |

Chaque point contient **2 445 826 lignes et 105 160 176,32 €**. Ces lignes du rapport décrivent le même ensemble à plusieurs étapes, donc il ne faut pas les additionner. La colonne `issues` additionne les anomalies détectées, dont plusieurs peuvent concerner une même transaction.

**Résultat final** — 0 ligne d’écart, 0,00 € d’écart et 0 anomalie. Les [tests](tests/test_reconcile.py) couvrent notamment deux montants intervertis dont la somme reste identique. Ce contrôle valide la conservation des données. Les limites de calibration de l’étape 01 restent applicables.

## Rejouer le projet

Utiliser l’environnement Python du projet avec les [dépendances](requirements.txt). Les données générées restent locales et sont ignorées par Git. Une reconstruction remplace les sorties des étapes relancées.

```powershell
# Installation initiale dans l’environnement prévu par le projet
powershell -ExecutionPolicy Bypass -File .\setup_env.ps1
& "$HOME\.venvs\fraudwatch\Scripts\Activate.ps1"
# Repartir des référentiels existants et poursuivre jusqu’à la dernière étape intégrée
python run_pipeline.py --from 1
# Reconstruire uniquement l’étoile, depuis data/staging/ ou data/clean/
python src/07_build_star.py
# Régénérer le fichier Tableau à partir de la base existante
python src/08_delivery_file.py
# Contrôler les sorties existantes sans régénérer les données (demande les fichiers bruts et les étapes 02 à 06)
python run_pipeline.py --from 9
```

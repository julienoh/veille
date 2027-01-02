# Synthèse pipeline — 30 derniers jours

Rétention glissante 30 jours. Append en bas (le plus récent en bas).

- `Résultat` : publie, rien_de_nouveau, rien_de_pertinent, degrade ou echec.
- `Détectés` : nouveaux articles collectés (hors déjà vus et en attente).
- `Trouvés` : articles admis à l'évaluation après plafonds (nouveaux + en attente).
- `RN` / `RL` / `Skim` : retenus en read_now / read_later / skim (entrent dans le digest).
- `Arch` : évalué mais non retenu (decision = archive), hors échecs.
- `Dédup` : articles rétrogradés par la phase 2.
- `Reportés` / `Abandonnés` : articles mis en attente / abandonnés sur ce run.
- `Échecs` : évaluations, déduplications et synthèses en échec.
- `Sources KO` : sources en erreur sur ce run (détail : sources-health.md).
- `Err` : erreurs survenues (cliquable → audit-errors.md).
- `Retenue%` : (RN + RL + Skim) / Trouvés.
- `Coût` : total facturé par le fournisseur LLM, runs sans bulletin compris.

| Date UTC | Résultat | Filtrage | Synthèse | Détectés | Trouvés | RN | RL | Skim | Arch | Dédup | Reportés | Abandonnés | Échecs | Sources KO | Err | Retenue% | Coût |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-03 13:13 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-04 09:07 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-04 19:40 UTC | — | dsv4-flash | dsv4-pro | — | 105 | 0 | 0 | 0 | 105 | 0 | — | — | — | — | [105](audit-errors.md) | 0% | — |
| 2026-12-05 14:08 UTC | — | dsv4-flash | dsv4-pro | — | 41 | 0 | 0 | 0 | 41 | 0 | — | — | — | — | [41](audit-errors.md) | 0% | — |
| 2026-12-05 22:59 UTC | — | dsv4-flash | dsv4-pro | — | 25 | 0 | 0 | 0 | 25 | 0 | — | — | — | — | [25](audit-errors.md) | 0% | — |
| 2026-12-06 14:17 UTC | — | dsv4-flash | dsv4-pro | — | 28 | 0 | 0 | 0 | 28 | 0 | — | — | — | — | [28](audit-errors.md) | 0% | — |
| 2026-12-06 23:10 UTC | — | dsv4-flash | dsv4-pro | — | 19 | 0 | 0 | 0 | 19 | 0 | — | — | — | — | [19](audit-errors.md) | 0% | — |
| 2026-12-07 16:48 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-08 05:35 UTC | — | dsv4-flash | dsv4-pro | — | 98 | 0 | 0 | 0 | 98 | 0 | — | — | — | — | [98](audit-errors.md) | 0% | — |
| 2026-12-08 22:17 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-09 18:46 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-10 20:43 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-11 21:50 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-12 20:32 UTC | — | dsv4-flash | dsv4-pro | — | 97 | 0 | 0 | 0 | 97 | 0 | — | — | — | — | [97](audit-errors.md) | 0% | — |
| 2026-12-13 19:49 UTC | — | dsv4-flash | dsv4-pro | — | 34 | 0 | 0 | 0 | 34 | 0 | — | — | — | — | [34](audit-errors.md) | 0% | — |
| 2026-12-14 22:13 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-16 00:59 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-16 15:53 UTC | — | dsv4-flash | dsv4-pro | — | 200 | 0 | 0 | 0 | 200 | 0 | — | — | — | — | [200](audit-errors.md) | 0% | — |
| 2026-12-16 23:22 UTC | — | dsv4-flash | dsv4-pro | — | 58 | 0 | 0 | 0 | 58 | 0 | — | — | — | — | [58](audit-errors.md) | 0% | — |
| 2026-12-17 11:32 UTC | — | dsv4-flash | dsv4-pro | — | 188 | 0 | 0 | 0 | 188 | 0 | — | — | — | — | [188](audit-errors.md) | 0% | — |
| 2026-12-17 21:02 UTC | — | dsv4-flash | dsv4-pro | — | 126 | 0 | 0 | 0 | 126 | 0 | — | — | — | — | [126](audit-errors.md) | 0% | — |
| 2026-12-18 11:04 UTC | — | dsv4-flash | dsv4-pro | — | 174 | 0 | 0 | 0 | 174 | 0 | — | — | — | — | [174](audit-errors.md) | 0% | — |
| 2026-12-18 21:01 UTC | — | dsv4-flash | dsv4-pro | — | 76 | 0 | 0 | 0 | 76 | 0 | — | — | — | — | [76](audit-errors.md) | 0% | — |
| 2026-12-19 10:35 UTC | — | dsv4-flash | dsv4-pro | — | 29 | 0 | 0 | 0 | 29 | 0 | — | — | — | — | [29](audit-errors.md) | 0% | — |
| 2026-12-19 15:46 UTC | — | dsv4-flash | dsv4-pro | — | 10 | 0 | 0 | 0 | 10 | 0 | — | — | — | — | [10](audit-errors.md) | 0% | — |
| 2026-12-19 20:10 UTC | — | dsv4-flash | dsv4-pro | — | 7 | 0 | 0 | 0 | 7 | 0 | — | — | — | — | [7](audit-errors.md) | 0% | — |
| 2026-12-20 10:41 UTC | — | dsv4-flash | dsv4-pro | — | 13 | 0 | 0 | 0 | 13 | 0 | — | — | — | — | [13](audit-errors.md) | 0% | — |
| 2026-12-20 16:01 UTC | — | dsv4-flash | dsv4-pro | — | 4 | 0 | 0 | 0 | 4 | 0 | — | — | — | — | [4](audit-errors.md) | 0% | — |
| 2026-12-20 20:30 UTC | — | dsv4-flash | dsv4-pro | — | 7 | 0 | 0 | 0 | 7 | 0 | — | — | — | — | [7](audit-errors.md) | 0% | — |
| 2026-12-20 22:55 UTC | rien_de_pertinent | dsv4-flash | dsv4-pro | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 3 | [3](audit-errors.md) | 0% | — |
| 2026-12-20 23:17 UTC | rien_de_nouveau | dsv4-flash | dsv4-pro | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | [3](audit-errors.md) | — | — |
| 2026-12-21 12:49 UTC | publie | dsv4-flash | dsv4-pro | 769 | 172 | 5 | 12 | 92 | 63 | 9 | 597 | 0 | 0 | 5 | [68](audit-errors.md) | 63% | — |
| 2026-12-21 23:29 UTC | publie | dsv4-flash | dsv4-pro | 101 | 200 | 4 | 17 | 128 | 51 | 2 | 1 | 0 | 0 | 4 | [81](audit-errors.md) | 74% | — |
| 2026-12-22 12:31 UTC | publie | dsv4-flash | dsv4-pro | 1599 | 168 | 5 | 16 | 103 | 44 | 8 | 1532 | 0 | 0 | 3 | [78](audit-errors.md) | 74% | — |
| 2026-12-22 21:51 UTC | publie | dsv4-flash | dsv4-pro | 57 | 157 | 4 | 9 | 106 | 38 | 1 | 0 | 0 | 0 | 2 | [71](audit-errors.md) | 76% | — |
| 2026-12-23 12:06 UTC | publie | dsv4-flash | dsv4-pro | 819 | 157 | 7 | 12 | 102 | 36 | 2 | 762 | 0 | 0 | 2 | [74](audit-errors.md) | 77% | — |
| 2026-12-23 21:52 UTC | publie | dsv4-flash | dsv4-pro | 66 | 166 | 7 | 13 | 109 | 37 | 0 | 0 | 0 | 0 | 2 | [76](audit-errors.md) | 78% | — |
| 2026-12-24 12:15 UTC | publie | dsv4-flash | dsv4-pro | 725 | 147 | 4 | 8 | 100 | 35 | 2 | 678 | 0 | 0 | 3 | [76](audit-errors.md) | 76% | — |
| 2026-12-24 21:54 UTC | publie | dsv4-flash | dsv4-pro | 35 | 135 | 3 | 6 | 99 | 27 | 1 | 0 | 39 | 0 | 3 | [113](audit-errors.md) | 80% | — |
| 2026-12-25 12:00 UTC | publie | dsv4-flash | dsv4-pro | 614 | 124 | 2 | 6 | 99 | 17 | 2 | 590 | 0 | 0 | 3 | [80](audit-errors.md) | 86% | — |
| 2026-12-25 21:54 UTC | publie | dsv4-flash | dsv4-pro | 11 | 111 | 3 | 3 | 97 | 8 | 1 | 0 | 1290 | 0 | 3 | [1370](audit-errors.md) | 93% | — |
| 2026-12-26 11:32 UTC | publie | dsv4-flash | dsv4-pro | 13 | 113 | 1 | 1 | 97 | 14 | 0 | 0 | 0 | 0 | 2 | [76](audit-errors.md) | 88% | — |
| 2026-12-26 20:43 UTC | publie | dsv4-flash | dsv4-pro | 8 | 108 | 1 | 1 | 97 | 9 | 0 | 0 | 562 | 0 | 2 | [640](audit-errors.md) | 92% | — |
| 2026-12-27 11:40 UTC | publie | dsv4-flash | dsv4-pro | 11 | 111 | 0 | 1 | 98 | 12 | 0 | 0 | 0 | 0 | 2 | [78](audit-errors.md) | 89% | — |
| 2026-12-27 21:19 UTC | publie | dsv4-flash | dsv4-pro | 7 | 107 | 0 | 3 | 100 | 4 | 0 | 0 | 478 | 0 | 2 | [557](audit-errors.md) | 96% | — |
| 2026-12-28 14:00 UTC | publie | dsv4-flash | dsv4-pro | 46 | 46 | 7 | 7 | 7 | 25 | 2 | 0 | 490 | 0 | 3 | [493](audit-errors.md) | 46% | — |
| 2026-12-29 00:54 UTC | publie | dsv4-flash | dsv4-pro | 46 | 46 | 5 | 17 | 11 | 13 | 1 | 0 | 0 | 0 | 2 | [3](audit-errors.md) | 72% | — |
| 2026-12-29 13:25 UTC | publie | dsv4-flash | dsv4-pro | 1455 | 153 | 8 | 7 | 97 | 41 | 3 | 1302 | 0 | 0 | 3 | [71](audit-errors.md) | 73% | — |
| 2026-12-29 22:39 UTC | publie | dsv4-flash | dsv4-pro | 46 | 146 | 8 | 11 | 101 | 26 | 4 | 0 | 0 | 0 | 2 | [77](audit-errors.md) | 82% | — |
| 2026-12-30 12:40 UTC | publie | dsv4-flash | dsv4-pro | 604 | 143 | 3 | 13 | 100 | 27 | 4 | 561 | 0 | 0 | 2 | [75](audit-errors.md) | 81% | — |
| 2026-12-30 16:03 UTC | publie | dsv4-flash | dsv4-pro | 25 | 125 | 4 | 4 | 96 | 21 | 0 | 0 | 0 | 0 | 2 | [74](audit-errors.md) | 83% | — |
| 2026-12-30 16:09 UTC | publie | dsv4-flash | dsv4-pro | 0 | 100 | 0 | 1 | 89 | 10 | 0 | 0 | 0 | 0 | 3 | [73](audit-errors.md) | 90% | 0,021 $ |
| 2026-12-30 16:16 UTC | publie | dsv4-flash | dsv4-pro | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | [2](audit-errors.md) | 100% | 0,001 $ |
| 2026-12-31 13:15 UTC | publie | dsv4-flash | dsv4-pro | 63 | 63 | 7 | 15 | 12 | 29 | 4 | 0 | 0 | 0 | 2 | [2](audit-errors.md) | 54% | 0,026 $ |
| 2027-01-01 13:46 UTC | publie | dsv4-flash | dsv4-pro | 56 | 56 | 6 | 10 | 9 | 31 | 3 | 0 | 0 | 0 | 2 | [2](audit-errors.md) | 45% | 0,020 $ |
| 2027-01-02 12:23 UTC | publie | dsv4-flash | dsv4-pro | 25 | 25 | 1 | 4 | 0 | 20 | 0 | 0 | 0 | 0 | 3 | [3](audit-errors.md) | 20% | 0,007 $ |

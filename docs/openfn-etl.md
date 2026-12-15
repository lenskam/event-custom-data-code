# Médiateur ETL — OpenHIM → OpenFN

Ce document couvre les sections **5. MEDIATOR ETL** de la documentation technique :
- 5.1 OpenHIM Mediator Mapping (décommissionné)
- 5.2 OpenFN (migration en cours)

---

## 1. OpenHIM Mediator Mapping

Le `openhim-mediator-mapping` est un service additionnel qui gère les transformations de données complexes.

**Statut :** ⚠️ **Déprécié — sera décommissionné.**

Ce service n'est plus utilisé. La transformation des données est désormais assurée par le médiateur Python (`event-custom-data-code`) pour l'Extract + Transform, et par OpenFN pour le Load vers SIGEC.

---

## 2. OpenFN (Migration en cours)

La plateforme d'interopérabilité est en cours de migration d'OpenHIM vers **OpenFN**. Cette migration se déroule sur les **semaines 4 à 18** du plan de travail (Axe 2 : Migration Technique et Déploiement).

### 2.1 Répartition des responsabilités

| Couche | Outil | Responsabilité |
|--------|-------|----------------|
| **Extract + Transform** | Mediator Python (ce repo) | Fetch depuis DHIS2, transformation orgUnit/CEC/DataElement/Option, logging dans `sync_log.db` |
| **Load** | OpenFN | Upsert des événements transformés vers SIGEC BUNEC |

### 2.2 Jobs OpenFN

| Job | Description | Statut |
|-----|-------------|--------|
| `extract-transform.js` | Appel du mediator `/event-custom-data-code?dry_run=true` avec pagination par curseur | Développé — en test |
| `load-sigec.js` | Upsert par lots vers SIGEC avec `source_ref` | Développé — en test |
| `sync-mappings.js` | Push des mapping CSV validés vers l'endpoint admin `/admin/mappings/{type}` | Développé |
| `healthcheck.js` | Polling `/health` et `/version` ; alerte en cas d'échec | Développé |

### 2.3 Étapes de Migration

| Étape | Activité | Délai | Livrable |
|-------|----------|-------|----------|
| 2.6 | Élaboration de la matrice de correspondance OpenHIM–OpenFN | Semaine 7 | Matrice de mapping validée |
| 2.7 | Installation et configuration de l'environnement OpenFN | Semaines 8–9 | Environnement prêt |
| 2.8 | Développement des jobs OpenFN (naissances) | Semaine 10 | Code OpenFN (Job 1) |
| 2.9 | Développement des jobs OpenFN (décès) | Semaine 11 | Code OpenFN (Job 2) |
| 2.10 | Validation des jobs OpenFN en environnement de test/sandbox | Semaines 12 | Rapport de tests |
| 2.11 | Déploiement du système de monitoring et d'alertes (Grafana/Prometheus) | Semaine 13 | Dashboard opérationnel (L4) |
| 2.12 | Migration en mode parallèle (shadow mode – OpenHIM + OpenFN) | Semaines 14–16 | Rapport de comparaison |
| 2.13 | Bascule officielle d'OpenHIM vers OpenFN (production) | Semaine 17 | — |
| 2.14 | Documentation de la participation au déploiement OpenFN | Semaine 17 | Rapport de participation (L5) |

### 2.4 Credentials OpenFn

| Credential | Champs | Description |
|------------|--------|-------------|
| `mediatorHttp` | `baseUrl`, `adminToken` | URL de base du mediator, token bearer admin (optionnel) |
| `sigecApi` | `baseUrl`, `apiKey` | URL de base du SIGEC, clé API |

### 2.5 Triggers

| Trigger | Type | Cron | Workflow |
|---------|------|------|----------|
| `daily-cron` | cron | `0 2 * * *` | extract-transform-load |
| `webhook` | webhook | `/webhook/extract-transform` | extract-transform-load |

### 2.6 Rollback

En cas d'échec des jobs OpenFN en production, le routage peut être reversé vers OpenHIM le temps d'enquêter, avant de retenter la bascule.

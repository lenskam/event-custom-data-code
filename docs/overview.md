# Présentation du Projet — Contexte, Objectif et Périmètre

Ce document couvre les sections **1.1 Contexte du Projet**, **1.2 Objectif de ce Document** et **1.3 Périmètre du Document** de la documentation technique d'interopérabilité DHIS2–SIGEC.

---

## 1. Contexte du Projet

Dans le cadre de l'Initiative **Data for Health (D4H)**, financée par **Bloomberg Philanthropies** et mise en œuvre par **Vital Strategies**, une solution d'interopérabilité a été déployée pour automatiser les échanges de données entre le **DHIS2** (système d'information sanitaire du MINSANTE) et le **SIGEC** (Système Intégré de Gestion de l'État Civil du BUNEC).

### Objectifs principaux

1. **Automatiser la transmission** des déclarations de naissances et de décès des formations sanitaires (FOSA) vers les centres d'état civil (CEC).
2. **Assurer un retour d'information fluide** du SIGEC vers le DHIS2 (statut des déclarations : Reçu, En cours, Validé, Rejeté).
3. **Garantir la résilience et la disponibilité** de l'interopérabilité entre les deux systèmes.
4. **Standardiser l'échange des données** entre le secteur sanitaire et le secteur de l'état civil.

### Parties prenantes

| Acteur | Rôle |
|--------|------|
| **Bloomberg Philanthropies** | Financement de l'initiative D4H |
| **Vital Strategies** | Mise en œuvre du programme |
| **MINSANTE** | Système source (DHIS2 — déclarations de naissances et décès) |
| **BUNEC** | Système cible (SIGEC — enregistrement de l'état civil) |
| **Consultant IT** | Kamdem Noubissi Lens Steve — IT Specialist, Yaoundé, Cameroun |
| **Contract Manager** | Benjamin Clapham, Regional Deputy Director, Latin America and Francophone Africa |

---

## 2. Objectif de ce Document

Ce document a pour objectif de fournir une **documentation technique complète** de l'infrastructure d'interopérabilité entre le système d'information sanitaire DHIS2 du MINSANTE et le système de gestion de l'état civil SIGEC du BUNEC.

Il est destiné aux **équipes techniques** (développeurs, administrateurs systèmes, DevOps) qui seront amenées à **maintenir, faire évoluer ou dépanner** cette plateforme après la fin de la mission du consultant IT Specialist (août 2026 – mars 2027).

---

## 3. Périmètre du Document

Ce document couvre :

| Domaine | Contenu |
|---------|---------|
| **Architecture** | Architecture technique globale de l'interopérabilité DHIS2 ↔ SIGEC |
| **DHIS2** | Configuration des systèmes DHIS2 (production et test), API utilisées |
| **OpenHIM** | Couche d'interopérabilité, configuration Docker Compose, canaux, alertes |
| **Médiateur ETL** | OpenHIM Mediator Mapping (décommissionné), migration vers OpenFN |
| **Opérations** | Scripts de sauvegarde et de surveillance (backup, watchdog) |
| **Procédures** | Procédures opérationnelles courantes (démarrage, arrêt, logs, dépannage) |
| **Bonnes pratiques** | Recommandations de sécurité, performance et monitoring |

Ce document **ne couvre pas** :

- Le détail métier des formulaires CRVS (naissances, décès) — géré par les équipes métiers MINSANTE/BUNEC
- La configuration interne de DHIS2 au-delà des endpoints API utilisés
- La configuration interne de SIGEC au-delà des interfaces d'échange

---

## 4. Références

| Document | Rôle |
|----------|------|
| Contrat Indépendant | Independent Contractor Agreement (01 Août 2026 – 31 Mars 2027) |
| Annexe A — Cahier des charges | Périmètre détaillé et livrables (L1–L9) |
| Rapport d'Audit | Étude diagnostique de l'interopérabilité DHIS2–SIGEC (janvier 2026) |
| Protocole MINSANTE–BUNEC | Cadre d'échange des données de déclaration des naissances et décès |
| Plan de Travail (L1) | Planning détaillé des 24 semaines de mission |

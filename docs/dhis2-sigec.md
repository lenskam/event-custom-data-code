# Systèmes Clients — DHIS2 et SIGEC

Ce document couvre les sections **2. SYSTEMS CLIENTS** de la documentation technique :
- 2.1 DHIS2 MINSANTE (Environnement de Production)
- 2.2 DHIS2 PLAY (Environnement de Test)
- 2.3 SIGEC BUNEC (Système Cible)

---

## 1. DHIS2 MINSANTE (Environnement de Production)

Le système DHIS2 du MINSANTE constitue la **source** des déclarations de naissances et de décès.

### 1.1 Informations Générales

| Attribut | Valeur |
|----------|--------|
| Système | DHIS2 |
| Version | 2.40 |
| Environnement | Production |
| URL | À renseigner (ex: `https://dhis2.minsante.cm`) |
| Type d'événements | Events (tracker) |

### 1.2 Variables Spécifiques

| Variable | Description | Utilisation |
|----------|-------------|-------------|
| `Statut_BUNEC` | Statut de la déclaration dans le SIGEC | Retour d'information (Reçu, En cours, Validé, Rejeté) |
| `UID_Declaration` | Identifiant unique de la déclaration | Suivi des événements entre DHIS2 et SIGEC |

### 1.3 API Utilisées

| Endpoint | Méthode | Description |
|----------|---------|-------------|
| `/api/tracker/events` | GET | Exportation des événements CRVS |
| `/api/tracker/events` | POST | Mise à jour des événements (Statut_BUNEC) |
| `/api/dataElements` | GET | Exportation des métadonnées |
| `/api/tracker/events/{id}` | GET | Exportation d'un événement par ID |

#### Exemple de requête GET

```
/api/tracker/events?orgUnit=cfCqpzvsgXZ&orgUnitMode=DESCENDENTS
&programStage=k0wtavEb314&fields=event,orgUnit,orgUnitName,occurredAt,updateAt,dataValues[dataElement,value]&updatedAfter=20251008&updatedBefore=20261023
```

#### Programmes CRVS

| Programme | UID |
|-----------|-----|
| Déclaration de naissance | `k0wtavEb314` |
| Déclaration de décès | `cEU0z2asLky` |

---

## 2. DHIS2 PLAY (Environnement de Test)

Environnement de test pour valider l'API et les scripts avant déploiement en production.

### 2.1 Informations Générales

| Attribut | Valeur |
|----------|--------|
| URL | `https://play.im.dhis2.org/stable-2-40-12/` |
| Version | DHIS2 2.40.12 |
| Utilisation | Tests de l'API et validation des scripts |
| Utilisateur | `admin` |
| Mot de passe | `district` |

### 2.2 Installation du Formulaire CRVS

Pour configurer l'environnement de test, procéder comme suit :

1. **Télécharger le paquetage métadata** : Récupérer le fichier `CRVS_declaration_des_naissances_FOSA.json` (disponible auprès du consultant).
2. **Importer le package** :
   - Accéder à l'interface DHIS2.
   - Authentifier et cliquer sur le bouton du menu puis sur **Import/export**.
   - Sélectionner le fichier JSON.
   - Cliquer sur **"Importer"**.
3. **Configuration des Unités d'Organisation** :
   - Vérifier que les FOSA et CEC sont configurés.
   - La FOSA test utilise l'UID : `ImspTQPwCqd` (Sierra Leone).
   - Refaire cette procédure après 24H pour tester à nouveau.

### 2.3 Tester le Retour d'Information

Pour tester le retour d'information du SIGEC vers DHIS2 :

**Requête POST pour mettre à jour le Statut_BUNEC :**

```bash
curl -X POST "https://play.im.dhis2.org/stable-2-40-12/api/tracker/events" \
-H "Authorization: Basic <credentials>" \
-H "Content-Type: application/json" \
-d '{
  "events": [{
    "event": "<UID_DE_L_EVENEMENT>",
    "program": "<PROGRAM_UID>",
    "orgUnit": "ImspTQPwCqd",
    "status": "ACTIVE",
    "dataValues": [{
      "dataElement": "<DATA_ELEMENT_UID_STATUT>",
      "value": "Reçu"
    }]
  }]
}'
```

### 2.4 Procédure de test

1. Exporter une déclaration du DHIS2 MINSANTE Prod.
2. Récupérer l'UID de l'événement.
3. Remplacer l'UID de la FOSA par `ImspTQPwCqd`.
4. Exécuter la requête POST avec la valeur `Statut_BUNEC`.
5. Vérifier que la mise à jour est visible dans l'événement.

---

## 3. SIGEC BUNEC (Système Cible)

Le SIGEC (Système Intégré de Gestion de l'État Civil) du BUNEC constitue la **cible** des déclarations de naissances et de décès exportées depuis DHIS2.

### 3.1 Architecture

Le système SIGEC est composé de plusieurs couches :

| Couche | Description | Rôle |
|--------|-------------|------|
| **Serveur Tampon** | Serveur intermédiaire BUNEC | Réception des déclarations depuis OpenHIM |
| **Serveur d'Interconnexion** | Point d'entrée des données | Distribution vers les CEC |
| **SIGEC Communal** | Base locale des CEC | Traitement et enregistrement des déclarations |

### 3.2 Flux de Données

Les déclarations de naissances et de décès sont exportées depuis DHIS2 via OpenHIM vers le Serveur Tampon du SIGEC, puis distribuées par le Serveur d'Interconnexion vers les SIGEC Communal des centres d'état civil (CEC) pour traitement et enregistrement.

Le retour d'information (Statut_BUNEC) suit le chemin inverse : SIGEC → DHIS2 via l'API `/api/tracker/events` POST.

### 3.3 Scripts Développés

| Script | Description | Statut |
|--------|-------------|--------|
| Exportation (DHIS2 → BUNEC) | Extraction des événements via `/api/tracker/events` | ✅ Fonctionnel |
| Mise à jour (BUNEC → DHIS2) | Mise à jour du Statut_BUNEC | 🔄 En test |

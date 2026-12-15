# Couche d'Interopérabilité — OpenHIM Core et Canaux

Ce document couvre les sections **3. COUCHE D'INTEROPÉRABILITÉ - OPENHIM** de la documentation technique :
- 3.3 Configuration OpenHIM Core (fichier de configuration, variables d'environnement)
- 3.4 Gestion des Canaux OpenHIM (canaux actifs)

Pour l'architecture globale OpenHIM et le déploiement Docker, voir `docs/ARCHITECTURE.md`. Pour le monitoring et les alertes OpenHIM, voir `docs/monitoring.md`.

---

## 1. Configuration OpenHIM Core

Le fichier de configuration principal est situé à :

```
./core/config/default.json
```

### 1.1 Sections clés

| Section | Description |
|---------|-------------|
| `email` | Configuration SMTP pour les alertes |
| `authentication` | Types d'authentification (Basic, Token, JWT) |
| `alerts` | Activation des alertes, période de polling |
| `reports` | Rapports quotidiens et hebdomadaires |

### 1.2 Variables d'Environnement OpenHIM

| Variable | Valeur | Description |
|----------|--------|-------------|
| `mongo_url` | `mongodb://...` | Connexion MongoDB |
| `api_authenticationTypes` | `["token","basic"]` | Types d'authentification API |
| `authentication_jwt_secretOrPublicKey` | `minsantebunec2022` | Clé secrète JWT |

---

## 2. Gestion des Canaux OpenHIM

Les canaux sont créés via la console OpenHIM pour orchestrer les flux de données entre DHIS2, le médiateur et SIGEC.

### 2.1 Canaux Actifs

| Canal | Description | Statut |
|-------|-------------|--------|
| `DHIS2-to-BUNEC-Birth` | Exportation des naissances | ✅ Actif |
| `DHIS2-to-BUNEC-Death` | Exportation des décès | ✅ Actif |
| `BUNEC-to-DHIS2-Status` | Retour du statut (feedback) | 🔄 En développement |

### 2.2 Configuration des Canaux

Les canaux sont gérés via la console OpenHIM (interface web). Chaque canal définit :

- **Source** : système d'origine (DHIS2, médiateur, SIGEC)
- **Destination** : système cible (médiateur, SIGEC, DHIS2)
- **Path pattern** : pattern d'URL pour le routage (ex: `^/event-custom-data-code$`)
- **Règles d'alerte** : codes HTTP, plages de codes, taux d'échec
- **Destinataires** : utilisateurs avec adresse email valide et rapports activés

### 2.3 Canal DHIS2 → BUNEC (Naissances et Décès)

Les déclarations sont exportées depuis DHIS2 vers OpenHIM, puis routées vers le médiateur `event-custom-data-code` sur le port 3005, qui transforme les données avant de les acheminer vers SIGEC via le channel downstream.

### 2.4 Canal BUNEC → DHIS2 (Statut des Déclarations)

Le retour d'information (Statut_BUNEC : Reçu, En cours, Validé, Rejeté) est envoyé depuis SIGEC vers DHIS2 via l'endpoint `/api/tracker/events` POST. Ce canal est encore en développement (statut : 🔄 En développement).

---

## 3. Variables d'Environnement du Médiateur (.env)

Le fichier `.env` à la racine du projet contient les variables sensibles :

```env
# MongoDB
MONGO_USER=minsantebunec
MONGO_PASSWORD=minsantebunec2022
MONGO_AUTH_DB=admin
MONGO_DB=vstrategy
MONGO_REPLICA_SET=mapper-mongo-set
MONGO_HOSTS=mapper-mongo-1:27017,mapper-mongo-2:27017,mapper-mongo-3:27017

# OpenHIM
OPENHIM_JWT_SECRET=minsantebunec2022
OPENHIM_JWT_ISSUER=openhim
OPENHIM_MEDIATOR_USERNAME=minsantebunec@openhim.org
OPENHIM_MEDIATOR_PASSWORD=minsantebunecadmin2022

# Email (pour les alertes)
EMAIL_FROM=alertes-openhim@votre-domaine.com
SMTP_USER=your-email@gmail.com
SMTP_PASS=your-app-password
```

> **⚠️ Sécurité** : Le fichier `.env` doit être exclu du versionnement (`.gitignore`). Ne jamais commettre de vrais identifiants.

---

## 4. Topologie Docker

L'infrastructure OpenHIM est déployée via Docker Compose avec les conteneurs suivants :

| Conteneur | Image | Limites Mémoire | Redémarrage |
|-----------|-------|-----------------|-------------|
| `mapper-mongo-1/2/3` | `mongo:4.4` | 512m / 256m | unless-stopped |
| `openhim-core` | `jembi/openhim-core:5` | 2048m / 1024m | unless-stopped |
| `openhim-console` | `jembi/openhim-console:1.13` | 256m / 128m | unless-stopped |
| `mapper` | `jembi/openhim-mediator-mapping:latest` | 512m / 256m | unless-stopped |

Tous les conteneurs sont sur le réseau externe `openhim-network`.

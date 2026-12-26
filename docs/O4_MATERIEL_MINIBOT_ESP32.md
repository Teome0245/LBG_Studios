# O4 — Matériel pour un futur mini-bot (ESP32 & servomoteurs)

**Mis à jour** : 2026-12-21  
**Statut** : en réserve (préparation achats — priorité actuelle = O1 Avatar / Compagnon)  
**Ticket lié** : [`SUJETS_OUVERTS.md`](SUJETS_OUVERTS.md) → `O4-INCARNATION-PHYSIQUE`

## Principe d'architecture LAN

**1 seule puce `ESP32-S3` suffit** : le cerveau IA reste sur le LAN (Gladys `.100` / `.111` / Strata `.10`), l'ESP32 ne gère que le **Wi-Fi, l'audio, les yeux et les moteurs**.

## Comparatif des 3 configurations

| Type de mini-bot | Puces ESP32 | Servomoteurs | Compléments indispensables | Budget env. |
| :--- | :--- | :--- | :--- | :---: |
| **A. Tête / Compagnon de bureau animé** *(idéal pour démarrer)* | **1 × `ESP32-S3`** *(N16R8, 8 Mo PSRAM)* | **2 à 3 servos `MG90S`** (pan gauche/droite, tilt haut/bas, + roulis ou oreilles) | Écran rond/OLED (yeux), micro I2S `INMP441`, ampli+HP `MAX98357A`, LED `WS2812B` | **25–40 €** |
| **B. Mini-bot roulant + tête** *(style Vector/Emo)* | **1 × `ESP32-S3`** | **2 servos `MG90S`** (tête) + **2 moteurs DC ou servos 360°** (roues) + driver `TB6612FNG` | Batterie `LiPo 2S` / `18650` + régulateur **5V 3A UBEC** dédié aux moteurs | **45–70 €** |
| **C. Mini bipède / quadrupède** *(Otto / mini-Spot)* | **1 × `ESP32-S3`** + **1 module `PCA9685`** *(contrôleur 16 servos I2C, ~4 €)* | • Bipède : **4 à 6 servos `MG90S`**<br>• Quadrupède : **8 à 12 servos `MG90S`** (ou servos série `STS3215` si plus grand) | Batterie `LiPo 2S` + UBEC **5V 5A** + pièces imprimées 3D | **70–150 €** |

## Panier malin pour démarrer sans se bloquer

- **2 × `ESP32-S3-DevKitC-1 (N16R8)`** (~8–10 €/u — 1 actif + 1 de secours/test).
- **1 lot de 4 à 6 servos `MG90S` (pignons métal)** (~15 € — éviter les `SG90` plastique).
- **1 module `PCA9685`** (~4 €) + **1 alimentation 5V 3A dédiée servos** *(règle d'or : ne jamais alimenter les servos par la broche 5V de l'ESP32)*.

## Simulation MuJoCo (avant achat / impression 3D)

Permet de valider le modèle mécanique et le futur protocole ESP32 ↔ Gladys en simulation avant d'acheter des pièces ou d'imprimer en 3D.

- **Installation** : créer un venv Python dédié puis installer `pip install mujoco` (open source, CPU suffisant pour un mini-bot).
- **Quand l'utiliser** :
  - **Configs A / B** (tête 2–3 servos, rover) : *optionnel* — utile surtout pour vérifier les butées mécaniques et les couples.
  - **Config C** (bipède / quadrupède / équilibrage dynamique) : *recommandé* avant achat et impression 3D (valide les lois PID/LQR et la stabilité).
- **Checklist *sim-to-real gap*** :
  - Mesurer le **centre de masse réel** et la masse totale avant d'ajuster le modèle.
  - Estimer le **moment d'inertie** (test pendule simple + gyroscope).
  - Prendre en compte le **jeu d'engrenage** (`2–3°` typiques sur micro-servos) et la non-linéarité de couple moteur.
  - Prévoir un **interrupteur de coupure facile d'accès** (évite que le robot se coupe ou force lors d'une chute).

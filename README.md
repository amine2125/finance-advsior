# ULYSSE

**Une application de placement simulée qui vérifie tes intentions contre les règles que tu as toi-même fixées, faits à l'appui.**
Datathon PolyFinances 2026 « AlphaForge AI » (Banque Nationale × AWS × PolyFinances).

> **Branche `dev`** : le moteur et le workflow agentique de ULYSSE, l'interface visuelle d'AEGIS, et les fonctionnalités d'AEGIS reprises dans ULYSSE : comptes (Amazon Cognito), questionnaire « Connaître son client », placements modifiables et argent fictif, agents Pour / Contre, recherche de nouvelles (SEC EDGAR, GDELT), visite guidée et leçons. Le one-pager et la vidéo sont produits à part.

> **Simulation, pas un conseil financier.** Aucune transaction réelle. ULYSSE ne dit jamais « achète », « vends » ou « tu devrais » : il montre si une intention est cohérente avec ton contrat, avec des preuves vérifiables. Profils et portefeuilles fictifs ; données publiques uniquement.

Ulysse s'est fait attacher au mât pour résister au chant des sirènes. Ici, les sirènes sont l'engouement du marché ; le mât, ce sont tes règles, écrites à froid.

## Ce que fait l'app

- **Le Contrat (à froid)** : tes règles (perte maximale en crise, horizon, concentration, techno, crypto, liquidités, ESG…), chacune avec son origine (« tu l'as dit » ou « valeur par défaut, hypothèse documentée »), versionnées ; les contradictions sont relevées.
- **Le Mât (à chaud)** : pendant la saisie d'un ordre simulé, chaque règle est vérifiée en code en ~10 ms ; selon la gravité : ✅ discret, ⚠ encadré ou ⛔ pause de réflexion, toujours avec « Continuer quand même » et « Modifier ma règle ».
- **La Vigie (en continu)** : chaque heure (ou à la demande, ou rejouée à une date passée), elle surveille la dérive du portefeuille, l'attention inhabituelle sur les titres suivis et le climat de marché, puis pré-calcule les signaux.
- **Le signal** : partout dans l'app, l'élément concerné s'allume (halo + pastille) ; un clic ouvre 2–3 faits, leurs preuves et des options.
- **Le dossier de décision** : Données → Constats → Analyse → Options → Explication ; chaque phrase étiquetée (MESURÉ, DOCUMENTÉ, HYPOTHÈSE, INCERTAIN) ; chaque chiffre cliquable vers sa preuve ; un vérificateur en code rejette tout chiffre sans preuve.
- **L'assistant (chatbot encadré)** : tu écris ce que tu envisages en français libre (« 20 000 $ dans NVIDIA », « et Tesla ? », « mon portefeuille respecte-t-il mes règles ? »). Le code comprend la question, calcule avec les mêmes outils que le reste de l'app (même niveau que le Mât) et vérifie chaque phrase ; le LLM peut seulement reformuler. Il ne recommande jamais, ne prédit rien, et le dit quand on le lui demande.
- **La machine à remonter le temps** : toute l'app à une date passée, avec seulement l'information publiée à cette date.
- **Comptes** (Amazon Cognito) : chaque compte ne voit que ses profils ; trois comptes de démonstration (profils de l'énoncé) pour le jury ; « Effacer mes données ».
- **Connaître son client** : trois mesures (tolérance, capacité, connaissances) ; la plus basse fixe la tolérance du contrat, chaque raison est affichée, l'âge n'est jamais utilisé.
- **Mes placements et l'argent fictif** : saisie, import CSV ou connexion simulée à un courtier ; « Enregistrer l'ordre » ou « Continuer quand même » applique l'achat aux vrais cours de clôture, payé avec les liquidités ; ventes et dépôts.
- **Agents Pour / Contre** : dans chaque dossier, deux agents argumentent sur les mêmes preuves ; chacune de leurs phrases passe par le vérificateur.
- **Sources officielles et presse** : dépôts SEC EDGAR et articles GDELT (regroupés quand ils reprennent la même nouvelle), jamais postérieurs à la date simulée.
- **Apprendre** : visite guidée au premier passage, « Comment ça marche ? » sur chaque écran, sept leçons de 2 minutes.

## Démarrage (local, sans AWS)

Prérequis : Python 3.12+, Node 20+. macOS ou Linux avec `make` ; sous Windows, commandes PowerShell plus bas.
Aucun fichier `.env` : en local, rien à configurer.

```bash
make setup        # environnement Python + dépendances de l'interface
make data         # construit le datapack de départ (internet requis ; facultatif : le serveur le fait au premier démarrage)
make test         # 142 tests, sans AWS ni réseau, LLM simulé
make web-build    # construit l'interface
make api          # serveur local : http://127.0.0.1:8000
make demo         # (autre terminal) remet la démo dans un état connu
make bench        # banc d'essai -> page Fiabilité
```

Développement de l'interface avec rechargement : `make api` puis `make web` (http://localhost:5173).

**Windows (PowerShell)**, sans `make` :

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -e "backend[data,api,aws,dev]"
cd frontend; npm install; cd ..
cd backend; .venv\Scripts\python -m ulysse.data.build; .venv\Scripts\python -m pytest -q
$env:ULYSSE_LLM = "simule"; .venv\Scripts\uvicorn ulysse.api.server:app --port 8000     # terminal 1
cd frontend; npm run dev                                                                    # terminal 2 : http://localhost:5173
```

Avec Bedrock en local : connecte-toi une fois avec l'AWS CLI (`aws configure` ou `aws sso login`), puis lance l'API avec `ULYSSE_LLM=bedrock` ; les identifiants sont lus par le SDK, jamais écrits dans le dépôt.

## Configuration

| Variable | Défaut | Rôle |
|---|---|---|
| `ULYSSE_LLM` | `simule` | `simule` (déterministe), `simule_defaut` (démo du vérificateur) ou `bedrock` |
| `ULYSSE_BEDROCK_MODEL` | `anthropic.claude-opus-5-5` | modèle ou profil d'inférence Bedrock (planifier et rédiger seulement) |
| `ULYSSE_ASOF` | date du jour (Toronto) | fixe « aujourd'hui » (ex. `2026-11-14`) pour une démo reproductible ; coupe aussi la mise à jour des données |
| `ULYSSE_ACTUALISATION` | `1` | `0` coupe la mise à jour automatique des données de marché |
| `ULYSSE_STORE` | local | `aws` : DynamoDB + S3 |
| `ULYSSE_KIT_DIR`, `ULYSSE_DATA_DIR`, `ULYSSE_DATAPACK_DIR`, `ULYSSE_LIVE_DIR`, `ULYSSE_STATE_DIR` | dossiers du dépôt | emplacements des données et de l'état |
| `ULYSSE_LLM_LIMITE_JOUR_USD` | 0 (aucun) | au-delà, rédaction par gabarit sans LLM, consignée |
| `ULYSSE_AUTH` | `aucune` | `cognito` : comptes Amazon Cognito (avec `ULYSSE_COGNITO_REGION`, `ULYSSE_COGNITO_CLIENT_ID`) |
| `ULYSSE_COMPTES_DEMO`, `ULYSSE_DEMO_MOT_DE_PASSE` | désactivé | comptes de démonstration du jury (mode `cognito`) |
| `ULYSSE_RECHERCHE_WEB` | `1` | `0` coupe la recherche SEC EDGAR / GDELT (tests, démo hors ligne) |
| `ULYSSE_SEC_USER_AGENT`, `ULYSSE_CACHE_RECHERCHE` | valeurs génériques | contact demandé par la SEC ; dossier du cache de recherche |
| `ULYSSE_LIMITE_REQ_PAR_MIN` | `180` | limite de débit générale par compte / IP (fenêtre glissante de 60 s, HTTP `429`, `0` désactive) |
| `ULYSSE_LIMITE_LLM_PAR_MIN` | `20` | limite stricte sur les routes lourdes / LLM (`/api/dossiers`, `/assistant`, `/api/vigie/executer`) |

Aucun secret dans le code ni dans le dépôt.

## Architecture

### Architecture Cloud AWS (Serverless, coût nul au repos)

![Architecture AWS ULYSSE](docs/aws-architecture.svg)

| Service AWS / Externe | Rôle dans ULYSSE | Pourquoi ce choix (sans sur-ingénierie) |
|---|---|---|
| **Amazon CloudFront** | Point d'entrée HTTPS unique : sert l'interface React (`/*`) depuis S3 et achemine `/api/*` vers l'URL de fonction Lambda via **Origin Access Control (OAC SigV4)** | Un seul domaine (aucun problème CORS), compression Gzip/Brotli, cache mondial, buckets et Lambda jamais exposés publiquement |
| **AWS Lambda** (1 seule fonction `arm64`, Python 3.12, Function URL) | Monolithe serverless (« Lambdalith ») : routeur HTTP `/api/*`, moteur d'analyse `numpy`, vérificateur déterministe, limiteur de débit intégré (`429`), orchestration des dossiers et exécution de la Vigie | Évite le découpage en microservices, les démarrages à froid multiples, la duplication du datapack de 6,5 Mo et la limite de 29 s d'API Gateway |
| **Amazon S3 (`UiBucket` & `DataBucket`)** | `UiBucket` : fichiers statiques compilés (`frontend/dist`). `DataBucket` : datapack de marché (~6,5 Mo, copié une seule fois par conteneur dans `/tmp/datapack`) et traces/dossiers > 300 Ko | Stockage chiffré (SSE-S3 AES-256), privé (accès public bloqué), coût négligeable (< 0,10 $/mois) |
| **Amazon DynamoDB** (`PAY_PER_REQUEST`) | Table unique (`pk` / `sk`) : profils, contrats versionnés, positions simulées, paquets de signaux pré-calculés, journal d'audit et compteur quotidien de budget LLM | Lecture en quelques millisecondes (< 300 ms pour les signaux), facturation à la requête (0 $ au repos dans l'offre gratuite) |
| **Amazon Cognito** (User Pool + Client public) | Authentification SRP directe depuis le navigateur (les mots de passe ne transitent jamais par le backend) ; jeton validé via `GetUser` (`x-ulysse-jeton`) | Isolation stricte des profils par compte + 3 comptes de démo auto-confirmés pour le jury ; gratuit jusqu'à 10 000+ utilisateurs actifs |
| **Amazon Bedrock** (Claude) | **Planifier** les outils d'analyse et **rédiger / reformuler** uniquement à partir des preuves calculées (sorties structurées Pydantic) | Aucun calcul ni décision par le LLM ; protégé par un plafond quotidien en USD (`ULYSSE_LLM_LIMITE_JOUR_USD`) avec repli automatique sur gabarit déterministe |
| **Amazon EventBridge Scheduler** | Déclencheur horaire (`rate(1 hour)`) qui invoque la même fonction Lambda avec l'action `vigie` | Pré-calcule la dérive, l'engouement, le régime de marché et pré-charge SEC EDGAR / GDELT sans serveur permanent |
| **AWS Budgets** | Alarme mensuelle de coût (alertes courriel à 80 % du réel et 100 % du prévisionnel) | Garde-fou financier au niveau du compte AWS |
| **SEC EDGAR & GDELT DOC 2.0** | Sources publiques externes interrogées en HTTPS (filtrées strictement `<= as_of` pour respecter la machine à remonter le temps, mises en cache dans `/tmp`) | Dépôts réglementaires officiels américains (`10-K`, `10-Q`, `8-K`) et couverture de presse mondiale dédoublonnée, sans clé API payante |

### Architecture logicielle (une seule base de code)

```
frontend/ (React + TypeScript)  ──/api──>  backend/ulysse (Python, une seule base de code)
                                             ├─ data/        datapack + vue « as-of » (aucune information future)
                                             ├─ analytics/   outils : risque, transparence des FNB, paris réels, rejeux, bootstrap, engouement, régimes
                                             ├─ contract/    contrat, évaluation des clauses, contradictions, ESG sur preuves
                                             ├─ policy.py    politique de signal (règles nommées, score de gravité)
                                             ├─ governance.py, verifier.py, writer.py, llm.py, orchestrator.py, vigie.py
                                             └─ api/         routes communes au serveur local et à la Lambda (+ limiteur de débit intégré)
infra/ (AWS SAM)   CloudFront → S3 (interface) + URL de fonction Lambda ; DynamoDB ; S3 (données, preuves, traces) ;
                   EventBridge Scheduler (Vigie horaire) ; Cognito ; Bedrock ; budget AWS — voir docs/aws.md
bench/             banc d'essai (scénarios étiquetés, propriétés, latence)
```

Le LLM ne fait que **planifier** (choisir des modules d'analyse), **rédiger** (à partir des seules preuves) et **reformuler** les réponses de l'assistant (vérifiées comme les dossiers). Tout calcul, toute règle et tout niveau de signal sont du code testé.

## Données

Jeu de départ AlphaForge (31 actifs, 2021-11-12 → 2026-11-12) + ajouts documentés : prolongation historique 2016–2021 (mêmes sources), pages vues Wikipedia (CC0), compositions de FNB (SSGA, iShares Canada), preuves ESG citées (fiche Vanguard, règles FTSE, 10-K de XOM, dépêche AP). Correction de l'anomalie CNQ du 2022-08-22 prouvée par le communiqué de CNQ. Catalogue complet : [docs/donnees.md](docs/donnees.md).

**Mise à jour automatique** : au démarrage, puis chaque jour vers 5 h (Toronto), le serveur local ajoute les jours qui manquent (mêmes sources) dans une nouvelle version sous `data/build/datapack-live/`, sans redémarrage. Les demandes des utilisateurs ne lisent que les données enregistrées. Si une source ne répond pas, l'app garde les dernières données, l'affiche et réessaie une heure plus tard. À la main : `make refresh`. Dates par source : page « À propos ».

## Documentation

| Document | Contenu |
|---|---|
| [docs/technique.md](docs/technique.md) | Méthodes et justification, données, hypothèses, explicabilité avec un exemple réel, validations, limites, améliorations |
| [docs/pitch.md](docs/pitch.md) | Plan, messages clés, chiffres sourcés |
| [docs/aws.md](docs/aws.md) | Architecture AWS, rôle et raison de chaque service, coût estimé |
| [docs/donnees.md](docs/donnees.md), [docs/hypotheses.md](docs/hypotheses.md) | Catalogue des sources ; hypothèses |
| [docs/design.md](docs/design.md), [docs/skills.md](docs/skills.md), [docs/ux/validation.md](docs/ux/validation.md) | Système de design, skills UX/UI, validation UX |
| [docs/decisions.md](docs/decisions.md), [docs/journal.md](docs/journal.md), [docs/audit.md](docs/audit.md) | Décisions, journal par phase, audit final |

## Limites (honnêtes)

- **Interface refaite (branche `fusion`)** : les mesures d'accessibilité et de performance de `docs/ux/validation.md` (axe, Lighthouse) portent sur l'ancienne interface ULYSSE et sont **à refaire**. Vérifié sur la nouvelle : compilation TypeScript sans erreur, build de production, parcours pilotés dans Chromium sans erreur de console.
- **Assistant** : sans mémoire de conversation (chaque message est traité seul) ; il ne comprend que les 31 actifs de l'univers et des formulations simples (montant, % du portefeuille, titre).

- **AWS pas encore déployé** : l'infrastructure (SAM) est écrite et validée localement (`cfn-lint`) et le paquet Lambda est construit, mais le déploiement attend les accès de l'équipe (phase 7). Les mesures avec Bedrock (taux de rejet réel du vérificateur, durée et coût par dossier, latence sur AWS) ne sont donc **pas encore mesurées**.
- Le LLM réel n'a pas encore été appelé : les dossiers de démonstration locale sont rédigés par un LLM simulé déterministe (gabarit), vérifiés par le même vérificateur.
- Compositions de QQQ et d'ESGV non disponibles (pas de téléchargement automatisable chez les émetteurs ; les dépôts N-PORT de la SEC exigent une adresse de contact déclarée) : ces fonds sont traités comme des blocs opaques, et l'app le dit.
- Composition historique de SPY non publiée par l'émetteur : en mode machine à remonter le temps, SPY est opaque avant la première composition enregistrée (date de `make data`).
- **Mise à jour des données** : seulement pendant que le serveur local tourne ; la Lambda sert le datapack envoyé au déploiement. La clôture d'un jour apparaît le lendemain matin vers 5 h (Toronto), quand Yahoo a publié les cours et dividendes du jour. Un dividende ajouté encore plus tard n'est pas repris. Compositions de FNB : un instantané par semaine.
- Preuves ESG limitées à quelques titres (XOM, ENB, ESGV) ; ailleurs « données insuffisantes ».
- Univers limité aux 31 actifs du jeu de départ ; un titre hors univers est signalé « non couvert ».
- Valeurs par défaut des clauses et seuils de la politique : hypothèses lisibles, pas une norme réglementaire.
- Scénarios du banc d'essai étiquetés par l'auteur du moteur après sa conception : biais possible.
- Biais du survivant (univers choisi en 2026) ; données Yahoo non certifiées ; valeurs FRED révisées.
- Anglais : interface seulement ; les textes générés et les explications restent en français.
- Les explications ne sont pas un avis juridique ; la ligne directrice de l'OCRI citée dans le pitch est une piste.

## Licences

Code : à définir par l'équipe. Skills tiers dans `.claude/skills/` : Apache-2.0 (Anthropic) et MIT (GitHub, Vercel), licences jointes. Données : conditions de chaque source dans [docs/donnees.md](docs/donnees.md) ; les téléchargements bruts restent dans un cache local non versionné.

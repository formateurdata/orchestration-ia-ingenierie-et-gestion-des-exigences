# Orchestration IA — Ingénierie et gestion des exigences

Un atelier en français pour passer d'un ticket et de pièces métier à une
spécification relue et approuvée, puis la faire évoluer. Quatre agents Claude
se partagent le travail. Tu arbitres les contradictions et tu décides seul de
l'approbation.

Deux façons de jouer l'atelier, avec les mêmes spécialistes et les mêmes
contrôles :

- **dans le chat de Claude Code**, l'orchestrateur est ton interlocuteur et
  délègue aux trois spécialistes ;
- **avec le pilote Python**, le code enchaîne les étapes et recueille tes
  décisions dans le terminal.

## Préparer le dossier

Depuis la racine de ce dossier, avec Python 3.11 ou ultérieur et uv :

```bash
uv sync --locked
```

Le mode chat en a besoin aussi : son hook de contrôle s'exécute avec `uv run`.

## Donner un ticket dans le chat avec les documents du projet

Dépose les originaux dans `mon-projet/documents/` (sous-dossiers acceptés).
Dans une session locale ouverte à la racine, écris « Nouveau ticket pour
mon-projet. [Ta demande.] Utilise mes documents et présente-moi le cadrage. »
L’atelier prend un instantané textuel par ticket. Le PDF utilise `pdftotext`
(Poppler) et conserve les numéros de page. Le DOCX fournit le texte du corps
du document, y compris le texte des cellules. Les images demandent un OCR
préalable. Le catalogue signale les pages sans texte et les formats ignorés.
Les fichiers Markdown et texte UTF-8 sont également acceptés.
L’orchestrateur choisit les blocs utiles au ticket et les annonce au cadrage.
Les contrôles portent sur cette sélection. L’ancien parcours `exemple/`
reste accessible par son nom.

## Jouer la démo dans le chat

1. Ouvre l'application Claude, choisis l'onglet **Code** et démarre une
   **nouvelle session locale**. Sélectionne le dossier
   `orchestration-ia-ingenierie-et-gestion-des-exigences/` comme projet.
   Le réglage `.claude/settings.json` sélectionne l'orchestrateur par défaut.
2. Dans la conversation, écris **« Lance l’atelier sur le dossier exemple.
   Présente-moi le cadrage et attends mon accord. »**
3. Réponds dans le même fil. Tu peux dire « Je valide le cadrage », arbitrer
   le conflit de statuts, puis demander une correction ou approuver la version
   relue. L’orchestrateur enregistre les livrables sous `essais/` et donne
   leurs chemins dans son bilan.

À chaque version, l'orchestrateur écrit `specification-vN.json`. Le hook
`verifier.py` contrôle aussitôt ce fichier et produit `specification-vN.md`.
Un JSON refusé ne donne pas de Markdown : l'orchestrateur reçoit l'erreur et
corrige. Les réglages du projet complètent ce contrôle :

- l'orchestrateur n'écrit que dans `essais/` et jamais la version Markdown ;
- les pièces, les fiches, le code et les attendus de l'évaluation lui sont
  fermés ;
- aucun CLAUDE.md n'est chargé automatiquement. Les conventions viennent
  du dossier métier que l'orchestrateur lit.

Le hook ne peut pas vérifier qu'une réponse ou une approbation vient bien de
toi. Le statut « APPROUVÉE » reste une écriture de l'orchestrateur, que la
trace permet de relire.

Pour modifier le projet lui-même avec Claude Code, ouvre une session depuis le
dossier parent : ces réglages ne s'y appliquent pas.

## Budget par ticket

Dans le chat, cinq délégations sont disponibles pour l’ensemble du ticket.
L’analyse réserve la possibilité de rédiger et de relire ensuite. Une correction
ciblée et sa revue tiennent dans les deux dernières places. Un refus de budget
suspend les délégations et l’orchestrateur consigne les travaux restants dans
la trace. Le compteur local persiste à la réouverture du même atelier. Les tours
propres à l’orchestrateur continuent de consommer des tokens.

Le pilote SDK utilise par défaut 1 USD par ticket et 0,35 USD par mission,
nouvel essai technique compris. Exemple pour un autre montant :

```bash
uv run --locked python atelier.py --budget-usd 2 --budget-mission-usd 0.50
```

Chaque appel réserve sa part avant l’envoi. Le coût estimé retourné par le SDK
remplace cette réservation, même après un refus. Une interruption ou un coût
indisponible laisse la somme réservée. Le SDK peut dépasser son estimation
pendant un appel. Avec `--reprendre`, le registre de l’atelier d’origine est
réutilisé. Un montant total fourni explicitement redéfinit son plafond.
Pour un atelier antérieur à ce registre, le suivi commence à la première reprise.

Le rédacteur reçoit les extraits cités et le relecteur retrouve le dossier
sélectionné complet. Dans le chat, Python réintègre les lignes sources dans le
JSON avant validation et publication du Markdown.

## Variante avec le pilote Python

```bash
uv run --locked python atelier.py
```

Le programme utilise le **Claude Agent SDK d'Anthropic**. Il faut un accès
aux modèles Haiku 5.5 et Sonnet 5.5, via une session Claude Code utilisable avec le SDK ou via
la variable d'environnement `ANTHROPIC_API_KEY`. Les appels réels consomment
des tokens et transmettent le dossier sélectionné à Claude. L'exemple fourni
contient uniquement des informations fictives.

1. Lis le périmètre et les missions. Saisis `/valider` pour accepter le
   cadrage ou décris la modification que tu veux y apporter. Le cadreur
   indique les amendements qu'il a retenus. Seuls ceux-là deviennent des
   sources citables.
2. Lis les questions et leurs références. La procédure permet l'annulation
   au statut « soumise ». L'entretien la permet encore au statut « validée ».
   Pour reproduire l'arbitrage proposé en démo, réponds à la question sur le
   statut par « Seul le demandeur peut annuler sa propre demande, uniquement
   au statut soumise. Au statut validée, l'annulation est refusée. »
3. Si l'analyste t'interroge sur « rapidement », tu peux répondre « C'est un
   souhait hors périmètre pour cette version. Aucune exigence de temps de
   réponse. » Les agents formulent les questions à partir des documents.
   Leur nombre et leur ordre peuvent varier. Tu peux aussi utiliser
   `/suspendre` pour laisser un point ouvert.
4. Lis la proposition et l'avis du relecteur. Saisis `/approuver` pour
   approuver cette version, écris une correction ou utilise `/suspendre` pour
   conserver la proposition. Une correction repasse par l'analyste avant la
   rédaction. La commande `/quitter` interrompt l'entretien.

Chaque lancement crée son propre dossier dans `essais/`. Chaque version y
figure deux fois : `specification-vN.json` pour les contrôles et la reprise,
`specification-vN.md` pour la lecture. `trace.md` conserve la chronologie,
les sources de départ, les livraisons, les refus du pilote, l'usage de tokens
et le coût de chaque appel.

Les réponses des agents arrivent par la sortie structurée du SDK. Leur schéma
n'accepte que les références connues : lignes sources, besoins et décisions.
Si ton environnement refuse cette sortie, relance avec `--sortie-texte`. Le
JSON est alors demandé dans le texte de la réponse et les mêmes contrôles
s'appliquent après coup.

## Ce que contrôle le code

Les deux modes appliquent les mêmes règles de `contrats.py`. Une livraison
refusée par le pilote donne lieu à une seule nouvelle tentative.

- Chaque référence cite une ligne réelle du dossier, un besoin, une décision
  ou un message du demandeur.
- Chaque besoin est couvert par une exigence ou écarté par une décision.
- Une exigence cite toutes les décisions qui portent sur ses besoins.
- Un nombre absent des sources et des décisions citées est refusé. Les
  identifiants et les références ne comptent pas comme des valeurs.
- Une exigence ne peut pas être plus impérative que son besoin sans décision
  du demandeur (`doit`, `devrait`, `peut`).
- Les identifiants EXG restent stables d'une version à l'autre.
- Un besoin déjà identifié ne disparaît pas de l'analyse.
- Le statut correspond à l'état réel : questions ouvertes, revue favorable
  ou défavorable, correction en attente.

Le relecteur vérifie ce que le code ne peut pas voir : le sens, les unités,
les exceptions et les nombres en lettres. Un besoin qu'il trouve dans les
pièces sans le voir dans l'analyse repart chez l'analyste, puis en arbitrage.

Chaque spécification se termine par une matrice de traçabilité. Elle donne,
pour chaque ligne source, les besoins et les exigences qui la citent. Elle
liste aussi les lignes rattachées à aucun besoin.

## Faire évoluer une spécification approuvée

Modifie le ticket ou les pièces du dossier métier, puis repars de la dernière
version approuvée d'un essai :

```bash
uv run --locked python atelier.py --reprendre essais/<essai-approuve>
```

Le pilote compare les lignes avant et après, puis affiche :
- les besoins et exigences touchés ;
- les décisions qui citent une ligne modifiée. Ces décisions sont caduques et
  la question te sera reposée.

Les autres décisions sont reprises. La numérotation des versions continue et
la spécification ouvre sur une section « Évolution ». Cette section liste les
exigences ajoutées, modifiées ou retirées.

Les sources sont identifiées par leur numéro de ligne. Insérer une ligne au
milieu d'une pièce décale toutes les suivantes. Ajoute plutôt les nouveaux
éléments en fin de pièce ou dans une nouvelle pièce.

## Mesurer sur un dossier sans indice

Le dossier `evaluation/frais/` traite d'un autre domaine : le remboursement
des frais de déplacement. Ses huit pièces cachent huit pièges qu'aucune fiche
ne nomme :
- délais en jours calendaires ou ouvrés ;
- plafond écrit en chiffres et en lettres ;
- négation avec exceptions ;
- acteur hors glossaire ;
- qualificatif vague ;
- justificatif contradictoire ;
- question du ticket sans réponse ;
- souhait à ne pas rendre obligatoire.

Les attendus sont dans `evaluation/attendus-frais.json`, hors du dossier lu
par les agents.

```bash
uv run --locked python evaluer.py --passages 3            # analyse seule
uv run --locked python evaluer.py --passages 3 --complet  # jusqu'à l'approbation
```

Le demandeur est simulé. Un piège compte comme trouvé si une question, ou un
besoin, cite toutes ses lignes. La série écrit `resultats.json` sous
`essais/` : taux par piège, refus du pilote, statut final et coût de chaque
passage. Chaque passage appelle Claude.

## Consulter un essai joué avec Claude

La [spécification issue de l’essai](demonstration/specification-v1.md) et la
[trace des quatre agents](demonstration/trace.md) proviennent d’un passage
avec Anthropic, joué avec une version antérieure du pilote : avant la
sortie structurée, les attributs d'exigence et la matrice. Pour cette
démonstration fictive, les réponses et l’accord final ont été saisis en
tenant le rôle du demandeur. La trace distribuée abrège les chemins locaux et
masque les identifiants de session.

## Essayer ton propre dossier

```text
mon-atelier/
├── ticket.md
├── CLAUDE.md
└── sources/
    ├── procedure.md
    └── entretien.txt
```

Seul `ticket.md` est obligatoire. `CLAUDE.md` contient le glossaire et les
conventions du projet. Mets les documents à citer dans `sources/` (Markdown
ou texte UTF-8). Un chemin et un numéro de ligne identifient chaque extrait.
La taille cumulée des entrées est limitée pour garder le coût de ce prototype
prévisible.

```bash
uv run --locked python atelier.py --projet /chemin/vers/mon-atelier --sortie /chemin/vers/mes-essais
```

## Modifier les agents

Les cinq fiches se trouvent dans `.claude/agents/`. Ouvre par exemple
`.claude/agents/orchestrateur.md`. Son en-tête YAML fixe le nom, le modèle,
l’effort et les outils. Le corps Markdown contient les consignes du rôle.
Depuis ce dossier, ouvre `claude` puis saisis `/agents` pour consulter les fiches.

Le pilote lit lui-même chaque fiche. Il passe son modèle, son effort et ses
consignes à la session du SDK, sans autre réglage ni CLAUDE.md. Il vérifie
ensuite dans la réponse le modèle réellement utilisé et consigne tout écart
dans la trace.

| Fiche | Mode | Modèle et effort | Responsabilité |
|---|---|---|---|
| [Orchestrateur](.claude/agents/orchestrateur.md) | chat | Sonnet 5.5, medium | Conduit la conversation, délègue et écrit les livrables contrôlés. |
| [Cadreur](.claude/agents/cadreur.md) | pilote | Haiku 5.5, medium | Délimite le dossier, propose les points d'attention et retient les amendements. |
| [Analyste](.claude/agents/analyste.md) | les deux | Sonnet 5.5, high | Rattache les besoins aux sources, garde leur degré d'obligation et prépare les arbitrages. |
| [Rédacteur](.claude/agents/redacteur.md) | les deux | Sonnet 5.5, medium | Formule les exigences, leurs attributs et leurs critères, puis corrige sa proposition. |
| [Relecteur](.claude/agents/relecteur.md) | les deux | Sonnet 5.5, high | Compare sources, décisions et exigences dans les deux sens et signale les besoins manquants. |

Le relecteur est la dernière garde avant ta décision. Il tourne donc sur le
même modèle que le rédacteur. Pour comparer avec un autre modèle, change la
ligne `model` de sa fiche et relance l'évaluation.

Les fiches portent les conventions françaises de l'équipe.
[Les références AFNOR et ISO](referentiel.md) situent les choix de méthode.

## Vérification locale

```bash
uv run --locked python -m pytest -q
uv run --locked python verifier.py essais/<essai>/specification-v1.json
```

La suite de tests utilise des agents simulés. Elle exerce le pilote, les
contrôles, le hook, la reprise et l'évaluation sans appeler Claude.
Le lancement de `atelier.py` et de `evaluer.py` utilise Claude.
Codes de sortie du pilote : 0 pour l'approbation, 1 pour un blocage technique et 2 pour
une suspension, une interruption ou une revue qui reste ouverte.

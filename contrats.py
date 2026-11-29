"""Échanges entre les agents, livrable versionné et vérifications factuelles du pilote."""
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Texte = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Refs = Annotated[list[Texte], Field(min_length=1)]
BesoinId = Annotated[str, Field(pattern=r"^BES-[0-9]{3}$")]
ExigenceId = Annotated[str, Field(pattern=r"^EXG-[0-9]{3}$")]
DecisionId = Annotated[str, Field(pattern=r"^DEC-[0-9]{3}$")]
Obligation = Literal["doit", "devrait", "peut"]
Statut = Literal["À ARBITRER", "À CORRIGER", "PROPOSÉE", "APPROUVÉE"]

# Les messages du demandeur cités comme sources : amendements du cadrage ou de la
# version proposée (pilote), messages du chat (mode Claude Code).
PREFIXES_DEMANDEUR = ("cadrage", "amendement-v", "demandeur:")
RANG = {"peut": 0, "devrait": 1, "doit": 2}


class Contrat(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Cadrage(Contrat):
    objectif: Texte
    perimetre: Texte
    mission_analyste: Texte
    mission_redacteur: Texte
    mission_relecteur: Texte
    amendements_retenus: list[int]


class Besoin(Contrat):
    id: BesoinId
    besoin: Texte
    obligation: Obligation
    sources: Refs


class Question(Contrat):
    question: Texte
    besoins: list[BesoinId] = Field(min_length=1)
    sources: Refs


class Analyse(Contrat):
    besoins: list[Besoin] = Field(min_length=1)
    questions: list[Question]


class Exigence(Contrat):
    id: ExigenceId
    enonce: Texte
    obligation: Obligation
    categorie: Literal["fonctionnelle", "non fonctionnelle", "contrainte"]
    critere: Texte
    verification: Texte
    justification: Texte
    besoins: list[BesoinId] = Field(min_length=1)
    sources: Refs
    decisions: list[Texte]


class Ecart(Contrat):
    besoin: BesoinId
    decision: Texte
    motif: Texte


class CorrectionsCiblees(Contrat):
    exigences: list[Exigence]


class Specification(Contrat):
    exigences: list[Exigence]
    ecartes: list[Ecart]


class BesoinSignale(Contrat):
    besoin: Texte
    obligation: Obligation
    sources: Refs


class Revue(Contrat):
    synthese: Texte
    corrections: list[Texte]
    questions: list[Question]
    besoins_manquants: list[BesoinSignale]


class Decision(Contrat):
    question: Texte
    besoins: list[BesoinId] = Field(min_length=1)
    sources: Refs
    reponse: Texte


class Dossier(Contrat):
    """État complet d'une version : écrit par le pilote, ou par l'orchestrateur du chat."""
    version: int = Field(ge=1)
    statut: Statut
    projet: Texte
    reference: Texte | None = None
    sources: dict[str, Texte]
    cadrage: Cadrage
    analyse: Analyse
    decisions: dict[DecisionId, Decision]
    specification: Specification
    revue: Revue | None = None
    questions_ouvertes: list[Question] = Field(default_factory=list)
    amendement_en_attente: Texte | None = None


def est_source_demandeur(cle):
    return cle.startswith(PREFIXES_DEMANDEUR)


def verifier_refs(refs, connues):
    absentes = set(refs) - set(connues)
    if absentes:
        raise ValueError("Références inconnues : " + ", ".join(sorted(absentes)))


def identifiants_uniques(objets):
    ids = {objet.id for objet in objets}
    if len(ids) != len(objets):
        raise ValueError("Identifiant dupliqué.")
    return ids


def verifier_questions(questions, besoins, sources):
    for q in questions:
        verifier_refs(q.sources, sources)
        verifier_refs(q.besoins, besoins)


def verifier_analyse(analyse, sources):
    ids = identifiants_uniques(analyse.besoins)
    for besoin in analyse.besoins:
        verifier_refs(besoin.sources, sources)
    verifier_questions(analyse.questions, ids, sources)


def verifier_conservation(analyse, precedente, stables):
    """Un besoin déjà identifié reste dans l'analyse tant qu'une de ses sources est stable."""
    ids = {b.id for b in analyse.besoins}
    for b in precedente.besoins:
        if b.id not in ids and set(b.sources) & set(stables):
            raise ValueError(f"{b.id} a disparu de l'analyse. Conserver ce besoin et son identifiant.")


def verifier_retenus(cadre, nombre):
    retenus = cadre.amendements_retenus
    if len(set(retenus)) != len(retenus) or any(not 1 <= i <= nombre for i in retenus):
        raise ValueError(f"amendements_retenus doit citer des numéros distincts entre 1 et {nombre}.")


def verifier_revue(revue, besoins, sources):
    verifier_questions(revue.questions, besoins, sources)
    for signale in revue.besoins_manquants:
        verifier_refs(signale.sources, sources)


# Identifiants et références de sources : leurs chiffres ne sont pas des valeurs métier.
REFERENCE = re.compile(r"\b(?:BES|EXG|DEC)-\d{3}\b|[\w./-]+\.(?:md|txt):\d+|\b(?:cadrage|amendement|demandeur)[\w-]*:\d+")


def nombres(texte):
    # Le sens, les unités et les nombres en lettres sont aussi examinés par le relecteur.
    texte = REFERENCE.sub(" ", texte)
    return {n.replace(",", ".") for n in re.findall(r"(?<!\w)\d+(?:[.,]\d+)?", texte)}


def verifier_references(spec, besoins, sources, decisions):
    identifiants_uniques(spec.exigences)
    for e in spec.exigences:
        verifier_refs(e.sources, sources)
        verifier_refs(e.decisions, decisions)
        verifier_refs(e.besoins, besoins)
    for ecart in spec.ecartes:
        verifier_refs([ecart.decision], decisions)
        verifier_refs([ecart.besoin], decisions[ecart.decision]["besoins"])


def verifier_spec(spec, analyse, sources, decisions):
    besoins = {b.id: b for b in analyse.besoins}
    verifier_references(spec, besoins, sources, decisions)
    couverts = set()
    for e in spec.exigences:
        concernees = [cle for cle, d in decisions.items() if set(d["besoins"]) & set(e.besoins)]
        for cle in concernees:
            if cle not in e.decisions:
                raise ValueError(f"{e.id} doit citer l'arbitrage {cle}.")
        if RANG[e.obligation] > max(RANG[besoins[b].obligation] for b in e.besoins) and not concernees:
            raise ValueError(f"{e.id} rend « {e.obligation} » un besoin moins impératif sans décision du demandeur.")
        fondement = [sources[s] for s in e.sources] + [decisions[d]["reponse"] for d in e.decisions]
        ajouts = nombres(" ".join((e.enonce, e.critere))) - nombres(" ".join(fondement))
        if ajouts:
            raise ValueError(f"{e.id} introduit des valeurs absentes des références : {sorted(ajouts)}")
        couverts.update(e.besoins)
    for ecart in spec.ecartes:
        if ecart.besoin in couverts:
            raise ValueError(f"{ecart.besoin} figure deux fois ou est aussi couvert.")
        couverts.add(ecart.besoin)
    if couverts != set(besoins):
        raise ValueError(f"Besoins sans traitement : {sorted(set(besoins) - couverts)}")


def verifier_revision(spec, precedente):
    """Empêche les renumérotations à énoncé constant et les réaffectations manifestes."""
    par_enonce = {e.enonce: e.id for e in precedente.exigences}
    par_id = {e.id: set(e.besoins) for e in precedente.exigences}
    for e in spec.exigences:
        if e.enonce in par_enonce and par_enonce[e.enonce] != e.id:
            raise ValueError(f"Conserver l'identifiant {par_enonce[e.enonce]} pour cet énoncé.")
        if e.id in par_id and par_id[e.id].isdisjoint(e.besoins):
            raise ValueError(f"{e.id} a changé de besoin. Utiliser un nouvel identifiant.")


def comparer_sources(anciennes, nouvelles):
    """Lignes de fichiers modifiées, retirées et ajoutées entre deux états du dossier."""
    a = {k: v for k, v in anciennes.items() if not est_source_demandeur(k)}
    n = {k: v for k, v in nouvelles.items() if not est_source_demandeur(k)}
    modifiees = sorted(k for k in a.keys() & n.keys() if a[k] != n[k])
    return modifiees, sorted(a.keys() - n.keys()), sorted(n.keys() - a.keys())


def impact(reference, sources):
    """Éléments de la version de référence qui citent une ligne modifiée ou retirée."""
    modifiees, retirees, ajoutees = comparer_sources(reference.sources, sources)
    touchees = set(modifiees) | set(retirees)
    besoins = [b.id for b in reference.analyse.besoins if touchees & set(b.sources)]
    exigences = [e.id for e in reference.specification.exigences
                 if touchees & set(e.sources) or set(besoins) & set(e.besoins)]
    caduques = [cle for cle, d in reference.decisions.items() if touchees & set(d.sources)]
    return {"lignes_modifiees": modifiees, "lignes_retirees": retirees, "lignes_ajoutees": ajoutees,
            "besoins_touches": besoins, "exigences_touchees": exigences, "decisions_caduques": caduques}


def verifier_dossier(d, fichiers, precedent=None):
    """Contrôle commun au pilote et au hook du chat. `fichiers` vient de la relecture du dossier métier."""
    manquantes = sorted(set(fichiers) - set(d.sources))
    if manquantes:
        raise ValueError("Lignes du dossier métier absentes de « sources » : " + ", ".join(manquantes))
    for cle, texte in d.sources.items():
        if cle in fichiers:
            if texte != fichiers[cle]:
                raise ValueError(f"{cle} ne reproduit pas la ligne du fichier : « {fichiers[cle]} ».")
        elif not est_source_demandeur(cle):
            raise ValueError(f"Source inconnue du dossier métier : {cle}")
    verifier_analyse(d.analyse, d.sources)
    besoins = {b.id for b in d.analyse.besoins}
    decisions = {cle: x.model_dump() for cle, x in d.decisions.items()}
    for x in d.decisions.values():
        verifier_refs(x.besoins, besoins)
        verifier_refs(x.sources, d.sources)
    verifier_questions(d.questions_ouvertes, besoins, d.sources)
    if d.revue:
        verifier_revue(d.revue, besoins, d.sources)
    spec = d.specification
    redigee = bool(spec.exigences or spec.ecartes)
    if d.statut == "À ARBITRER":
        # Une version en attente d'arbitrage peut montrer le dernier brouillon.
        if not d.questions_ouvertes:
            raise ValueError("Le statut « À ARBITRER » exige au moins une question ouverte.")
        verifier_references(spec, besoins, d.sources, decisions)
        return
    if not redigee:
        raise ValueError(f"Le statut « {d.statut} » exige une spécification rédigée.")
    verifier_spec(spec, d.analyse, d.sources, decisions)
    if precedent and precedent.specification.exigences:
        if d.version <= precedent.version:
            raise ValueError(f"La version {d.version} doit suivre la version {precedent.version}.")
        verifier_revision(spec, precedent.specification)
    favorable = d.revue is not None and not (d.revue.corrections or d.revue.questions or d.revue.besoins_manquants)
    if d.statut == "À CORRIGER" and favorable and not d.amendement_en_attente:
        raise ValueError("Le statut « À CORRIGER » exige une revue défavorable ou une correction en attente.")
    if d.statut in ("PROPOSÉE", "APPROUVÉE") and (not favorable or d.questions_ouvertes or d.amendement_en_attente):
        raise ValueError(f"Le statut « {d.statut} » exige une revue favorable et aucun point ouvert.")


def schema_contraint(contrat, **listes):
    """Schéma JSON autonome (sans $ref) où chaque champ nommé dans `listes` n'accepte que ces valeurs.

    Exemple : `sources=...` restreint toute propriété `sources` aux clés connues. Une liste
    vide laisse le champ libre ; la vérification du pilote reste alors la seule garde.
    """
    brut = contrat.model_json_schema()
    definitions = brut.pop("$defs", {})
    valeurs = {nom: sorted(v) for nom, v in listes.items() if v}

    def resoudre(noeud, nom=None):
        if isinstance(noeud, list):
            return [resoudre(x) for x in noeud]
        if not isinstance(noeud, dict):
            return noeud
        if "$ref" in noeud:
            return resoudre(definitions[noeud["$ref"].rsplit("/", 1)[-1]], nom)
        sortie = {}
        for cle, valeur in noeud.items():
            if cle in ("title", "minLength"):
                continue
            if cle == "properties":
                sortie[cle] = {prop: resoudre(s, prop) for prop, s in valeur.items()}
            else:
                sortie[cle] = resoudre(valeur, nom if cle == "items" else None)
        if nom in valeurs and sortie.get("type") in ("string", "integer"):
            sortie.pop("pattern", None)
            sortie["enum"] = valeurs[nom]
        return sortie

    return resoudre(brut)

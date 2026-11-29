"""Données et agents simulés partagés par les tests. Aucun appel à Claude."""
import asyncio

from agents_claude import Journal
from atelier import atelier
from contrats import Analyse, Cadrage, Dossier, Revue, Specification

SOURCES = {"ticket.md:1": "Seul l’auteur peut annuler.", "sources/note.txt:2": "Annulation après validation ?"}
BESOIN = {"id": "BES-001", "besoin": "Annuler selon le statut.", "obligation": "doit", "sources": list(SOURCES)}
QUESTION = {"question": "Le statut validé autorise-t-il l’annulation ?", "besoins": ["BES-001"], "sources": list(SOURCES)}
ANALYSE = Analyse(besoins=[BESOIN], questions=[QUESTION])
EXIGENCE = {"id": "EXG-001", "enonce": "Le portail refuse l’annulation au statut validé.", "obligation": "doit",
            "categorie": "fonctionnelle", "critere": "La demande validée garde son statut.",
            "verification": "Essai fonctionnel", "justification": "Le demandeur a tranché le statut limite.",
            "besoins": ["BES-001"], "sources": list(SOURCES), "decisions": ["DEC-001"]}
DECISIONS = {"DEC-001": {**QUESTION, "reponse": "Non, le statut validé interdit l’annulation."}}
CADRAGE = Cadrage(objectif="Annuler", perimetre="Statut", mission_analyste="Comparer",
                  mission_redacteur="Spécifier", mission_relecteur="Vérifier", amendements_retenus=[])
FAVORABLE = Revue(synthese="Revue du statut", corrections=[], questions=[], besoins_manquants=[])


def dossier(**champs):
    base = dict(version=1, statut="PROPOSÉE", projet=".", sources=SOURCES, cadrage=CADRAGE, analyse=ANALYSE,
                decisions=DECISIONS, specification=Specification(exigences=[EXIGENCE], ecartes=[]), revue=FAVORABLE)
    return Dossier(**{**base, **champs})


class EquipeEssai:
    """`scenario` donne, par rôle, les livraisons successives ; à défaut, la livraison type."""

    def __init__(self, echec=False, scenario=None):
        self.appels = []
        self.contextes = []
        self.echec = echec
        self.scenario = {role: list(livraisons) for role, livraisons in (scenario or {}).items()}

    async def appeler(self, role, mission, contexte, contrat, verifier=None, schema=None):
        assert schema is not None
        self.appels.append(role)
        self.contextes.append((role, contexte))
        if self.scenario.get(role):
            resultat = self.scenario[role].pop(0)
        elif contrat is Cadrage:
            resultat = CADRAGE
        elif contrat is Analyse:
            resultat = ANALYSE
        elif contrat is Specification:
            assert "DEC-001" in contexte["decisions"]
            resultat = Specification(exigences=[EXIGENCE], ecartes=[])
        else:
            resultat = Revue(synthese="Revue du statut", corrections=["Préciser le critère"] if self.echec else [],
                             questions=[], besoins_manquants=[])
        if verifier:
            verifier(resultat)
        return resultat


def jouer(dossier_essai, avis, echec=False, scenario=None, reference=None, sources=SOURCES):
    dossier_essai.mkdir(parents=True, exist_ok=True)
    equipe = EquipeEssai(echec, scenario)
    reponses = iter(avis)
    code = asyncio.run(atelier(dict(sources), equipe, Journal(dossier_essai), lambda *_: next(reponses),
                               reference=reference))
    return code, equipe

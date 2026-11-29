import asyncio
import json

from contrats import Question
from donnees import DECISIONS, QUESTION, SOURCES, EquipeEssai, dossier
from evaluer import REPONSE_PAR_DEFAUT, Demandeur, passage, piege_trouve
from livrables import RACINE, lire_dossier

QUESTION_PIEGE = {"id": "T1", "attendu": "question", "lignes": list(SOURCES), "reponse": DECISIONS["DEC-001"]["reponse"]}
BESOIN_FAIBLE = {"id": "T2", "attendu": "besoin", "lignes": ["ticket.md:1"], "obligations": ["peut"]}


def test_attendus_designent_des_lignes_du_dossier():
    attendus = json.loads((RACINE / "evaluation" / "attendus-frais.json").read_text(encoding="utf-8"))
    sources, _ = lire_dossier((RACINE / "evaluation" / attendus["dossier"]).resolve())
    for piege in attendus["pieges"]:
        assert set(piege["lignes"]) <= set(sources), piege["id"]


def test_piege_trouve():
    d = dossier()
    assert piege_trouve(QUESTION_PIEGE, d)
    assert not piege_trouve(BESOIN_FAIBLE, d)
    assert piege_trouve({**BESOIN_FAIBLE, "obligations": ["doit"]}, d)


def test_demandeur_simule():
    question = Question(**QUESTION)
    analyse = Demandeur([QUESTION_PIEGE], complet=False)
    assert analyse("/valider pour accepter") == "/valider" and analyse("Ta décision", question) == "/suspendre"
    complet = Demandeur([QUESTION_PIEGE], complet=True)
    assert complet("Ta décision", question) == QUESTION_PIEGE["reponse"]
    assert complet("Ta décision", Question(**{**QUESTION, "sources": ["ticket.md:1"]})) == REPONSE_PAR_DEFAUT
    assert complet("Après lecture : /approuver") == "/approuver"


def jouer_passage(tmp_path, complet):
    return asyncio.run(passage(SOURCES, "", ".", [QUESTION_PIEGE, BESOIN_FAIBLE], tmp_path / "passage-1", complet,
                               fabrique=lambda *_: EquipeEssai()))


def test_passage_analyse(tmp_path):
    r = jouer_passage(tmp_path, complet=False)
    assert r["code"] == 2 and r["statut"] == "À ARBITRER"
    assert r["pieges_trouves"] == ["T1"] and r["pieges_manques"] == ["T2"]


def test_passage_complet(tmp_path):
    r = jouer_passage(tmp_path, complet=True)
    assert r["code"] == 0 and r["statut"] == "APPROUVÉE" and r["refus_du_pilote"] == 0

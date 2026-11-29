from pathlib import Path

import pytest

from atelier import lire_dossier, prochain_dec
from contrats import Analyse, Besoin, BesoinSignale, Revue, Specification, verifier_analyse, verifier_revision, verifier_spec
from donnees import ANALYSE, BESOIN, CADRAGE, DECISIONS, EXIGENCE, FAVORABLE, QUESTION, SOURCES, jouer
from livrables import charger, charger_reference

BES_002 = Besoin(id="BES-002", besoin="Informer l’auteur du refus.", obligation="doit", sources=["sources/note.txt:2"])
EXG_002 = {**EXIGENCE, "id": "EXG-002", "enonce": "Le portail informe l’auteur du refus.",
           "critere": "L’auteur voit le refus.", "besoins": ["BES-002"], "sources": ["sources/note.txt:2"],
           "decisions": []}


def test_tour_complet(tmp_path):
    statut, equipe = jouer(tmp_path, ["/valider", DECISIONS["DEC-001"]["reponse"], "/approuver"])
    assert statut == 0 and equipe.appels == ["cadreur", "analyste", "redacteur", "relecteur"]
    rendu = (tmp_path / "specification-v1.md").read_text()
    assert all(x in rendu for x in ("APPROUVÉE", "DEC-001", "BES-001", "EXG-001", "sources/note.txt:2"))
    assert charger(tmp_path / "specification-v1.json").statut == "APPROUVÉE"


def test_arbitrage_suspendu(tmp_path):
    statut, equipe = jouer(tmp_path, ["/valider", "/suspendre"])
    assert statut == 2 and "redacteur" not in equipe.appels
    assert "À ARBITRER" in (tmp_path / "specification-v1.md").read_text()


def test_approbation_explicite(tmp_path):
    statut, _ = jouer(tmp_path, ["/valider", "Non.", "/suspendre"])
    assert statut == 2 and "PROPOSÉE" in (tmp_path / "specification-v1.md").read_text()


def test_relecture_bornee(tmp_path):
    statut, equipe = jouer(tmp_path, ["/valider", "Non."], echec=True)
    assert statut == 2 and equipe.appels.count("redacteur") == 3
    assert "À CORRIGER" in (tmp_path / "specification-v3.md").read_text()


def test_amendement_conserve_versions(tmp_path):
    statut, equipe = jouer(tmp_path, ["/valider", "Non.", "Employer le verbe refuser.", "/approuver"])
    assert statut == 0 and "PROPOSÉE" in (tmp_path / "specification-v1.md").read_text()
    assert "amendement-v1:1" in (tmp_path / "specification-v2.md").read_text()
    # La correction repasse par l'analyste ; la question déjà tranchée n'est pas reposée.
    assert equipe.appels == ["cadreur", "analyste", "redacteur", "relecteur", "analyste", "redacteur", "relecteur"]
    redaction = [c for role, c in equipe.contextes if role == "redacteur"][-1]
    assert redaction["corrections_du_demandeur"] == {"amendement-v1:1": "Employer le verbe refuser."}


@pytest.mark.parametrize("retenus, attendu", [([], False), ([1], True)])
def test_amendement_du_cadrage(tmp_path, retenus, attendu):
    scenario = {"cadreur": [CADRAGE, CADRAGE.model_copy(update={"amendements_retenus": retenus})]}
    statut, equipe = jouer(tmp_path, ["Ajouter le gestionnaire.", "/valider", "/suspendre"], scenario=scenario)
    assert statut == 2 and equipe.appels[:2] == ["cadreur", "cadreur"]
    sources = charger(tmp_path / "specification-v1.json").sources
    assert ("cadrage-v1:1" in sources) is attendu


def test_besoin_manquant_repasse_par_l_analyste(tmp_path):
    signale = BesoinSignale(besoin=BES_002.besoin, obligation="doit", sources=BES_002.sources)
    scenario = {
        "relecteur": [Revue(synthese="Un besoin manque.", corrections=[], questions=[], besoins_manquants=[signale]),
                      FAVORABLE],
        "analyste": [ANALYSE, Analyse(besoins=[BESOIN, BES_002], questions=[QUESTION])],
        "redacteur": [Specification(exigences=[EXIGENCE], ecartes=[]),
                      Specification(exigences=[EXIGENCE, EXG_002], ecartes=[])],
    }
    statut, equipe = jouer(tmp_path, ["/valider", DECISIONS["DEC-001"]["reponse"], "/approuver"], scenario=scenario)
    assert statut == 0
    assert equipe.appels == ["cadreur", "analyste", "redacteur", "relecteur", "analyste", "redacteur", "relecteur"]
    assert "Besoin manquant signalé" in (tmp_path / "specification-v1.md").read_text()
    assert charger(tmp_path / "specification-v2.json").statut == "APPROUVÉE"


def test_reprise_d_une_version_approuvee(tmp_path):
    jouer(tmp_path / "initial", ["/valider", DECISIONS["DEC-001"]["reponse"], "/approuver"])
    chemin_ref, ref = charger_reference(tmp_path / "initial")
    sources = {**SOURCES, "sources/note.txt:2": "Annulation possible avant validation.",
               "sources/note.txt:3": "L’auteur voit le refus."}
    bes_002 = BES_002.model_copy(update={"sources": ["sources/note.txt:3"]})
    exg_002 = {**EXG_002, "sources": ["sources/note.txt:3"]}
    scenario = {"analyste": [Analyse(besoins=[BESOIN, bes_002], questions=[QUESTION])],
                "redacteur": [Specification(exigences=[{**EXIGENCE, "decisions": ["DEC-002"]}, exg_002], ecartes=[])]}
    statut, _ = jouer(tmp_path / "evolution", ["/valider", "Le statut validé interdit l’annulation.", "/approuver"],
                      scenario=scenario, reference=(chemin_ref, ref), sources=sources)
    assert statut == 0
    nouvelle = charger(tmp_path / "evolution" / "specification-v2.json")
    assert nouvelle.reference == chemin_ref and list(nouvelle.decisions) == ["DEC-002"]
    rendu = (tmp_path / "evolution" / "specification-v2.md").read_text()
    assert all(x in rendu for x in ("Évolution depuis la version 1 approuvée", "Ligne modifiée — `sources/note.txt:2`",
                                    "Décisions caduques, à reprendre — DEC-001", "Exigences ajoutées — EXG-002"))


def test_prochain_dec_ne_reutilise_pas_un_identifiant():
    assert prochain_dec({}, ["DEC-001"]) == "DEC-002"
    assert prochain_dec({"DEC-003": {}}) == "DEC-004"


@pytest.mark.parametrize("changement", [
    {"enonce": "Le portail répond en 48 heures."},
    {"critere": "Réponse sous 48h."},
    {"id": "EXG-002", "sources": ["inventée"]},
    {"decisions": []},
    {"decisions": ["DEC-099"]},
    {"besoins": ["BES-002"]},
])
def test_integrite_des_exigences(changement):
    spec = Specification(exigences=[{**EXIGENCE, **changement}], ecartes=[])
    with pytest.raises(ValueError):
        verifier_spec(spec, ANALYSE, SOURCES, DECISIONS)


def test_besoin_oublie_et_doublon():
    for lignes in ([], [EXIGENCE, EXIGENCE]):
        with pytest.raises(ValueError):
            verifier_spec(Specification(exigences=lignes, ecartes=[]), ANALYSE, SOURCES, DECISIONS)


def test_source_analyse():
    with pytest.raises(ValueError):
        verifier_analyse(ANALYSE, {"autre": "texte"})


def test_exemple_et_sources(tmp_path):
    sources, regles = lire_dossier(Path(__file__).resolve().parents[1] / "exemple")
    assert "ticket.md:1" in sources and "sources/procedure.md:4" in sources and regles
    (tmp_path / "ticket.md").symlink_to(Path(__file__))
    with pytest.raises(ValueError):
        lire_dossier(tmp_path)


def test_identifiant_stable():
    premiere = Specification(exigences=[EXIGENCE], ecartes=[])
    seconde = Specification(exigences=[{**EXIGENCE, "id": "EXG-008"}], ecartes=[])
    with pytest.raises(ValueError, match="EXG-001"):
        verifier_revision(seconde, premiere)

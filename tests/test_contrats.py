import json

import pytest

from contrats import (Analyse, Cadrage, Revue, Specification, comparer_sources, nombres, schema_contraint,
                      verifier_conservation, verifier_dossier, verifier_retenus, verifier_revue, verifier_spec)
from donnees import ANALYSE, BESOIN, CADRAGE, DECISIONS, EXIGENCE, QUESTION, SOURCES, dossier


def test_nombres_ignore_identifiants_et_references():
    assert nombres("Conformément à BES-002, DEC-001 et sources/procedure.md:4, voir amendement-v1:1.") == set()
    assert nombres("Réponse sous 48 h ou 2,5 jours.") == {"48", "2.5"}


def test_schema_contraint_ferme_les_references():
    ids, decisions = ["BES-001"], list(DECISIONS)
    schema = schema_contraint(Specification, sources=SOURCES, besoins=ids, besoin=ids, decisions=decisions, decision=decisions)
    texte = json.dumps(schema)
    assert "$ref" not in texte and "$defs" not in texte and "minLength" not in texte
    exigence = schema["properties"]["exigences"]["items"]["properties"]
    assert exigence["sources"]["items"]["enum"] == sorted(SOURCES)
    assert exigence["besoins"]["items"]["enum"] == ids and "pattern" not in exigence["besoins"]["items"]
    assert exigence["decisions"]["items"]["enum"] == decisions
    assert exigence["obligation"]["enum"] == ["doit", "devrait", "peut"]
    assert schema["properties"]["ecartes"]["items"]["properties"]["decision"]["enum"] == decisions
    assert schema["additionalProperties"] is False


def test_schema_sans_liste_laisse_le_champ_libre():
    schema = schema_contraint(Specification, sources=SOURCES, decisions=[])
    assert "enum" not in schema["properties"]["exigences"]["items"]["properties"]["decisions"]["items"]
    analyse = schema_contraint(Analyse, sources=SOURCES)
    question = analyse["properties"]["questions"]["items"]["properties"]
    assert "pattern" in question["besoins"]["items"] and question["sources"]["items"]["enum"] == sorted(SOURCES)
    cadrage = schema_contraint(Cadrage, amendements_retenus=range(1, 3))
    assert cadrage["properties"]["amendements_retenus"]["items"]["enum"] == [1, 2]


def test_obligation_renforcee_sans_decision():
    souhait = Analyse(besoins=[{**BESOIN, "obligation": "peut"}], questions=[])
    spec = Specification(exigences=[{**EXIGENCE, "decisions": []}], ecartes=[])
    with pytest.raises(ValueError, match="moins impératif"):
        verifier_spec(spec, souhait, SOURCES, {})
    verifier_spec(Specification(exigences=[EXIGENCE], ecartes=[]), souhait, SOURCES, DECISIONS)


def test_conservation_des_besoins():
    vide = Analyse(besoins=[{**BESOIN, "id": "BES-002"}], questions=[])
    with pytest.raises(ValueError, match="BES-001"):
        verifier_conservation(vide, ANALYSE, set(SOURCES))
    verifier_conservation(vide, ANALYSE, {"autre:1"})


def test_amendements_retenus_et_revue():
    for retenus in ([2], [1, 1], [0]):
        with pytest.raises(ValueError):
            verifier_retenus(CADRAGE.model_copy(update={"amendements_retenus": retenus}), 1)
    revue = Revue(synthese="s", corrections=[], questions=[],
                  besoins_manquants=[{"besoin": "b", "obligation": "doit", "sources": ["inventée:1"]}])
    with pytest.raises(ValueError):
        verifier_revue(revue, {"BES-001"}, SOURCES)


def test_dossier_coherent():
    verifier_dossier(dossier(), SOURCES)
    # En attente d'arbitrage, le dernier brouillon peut ne pas couvrir un besoin ajouté depuis.
    complement = Analyse(besoins=[BESOIN, {**BESOIN, "id": "BES-002"}], questions=[])
    verifier_dossier(dossier(statut="À ARBITRER", questions_ouvertes=[QUESTION], analyse=complement, revue=None), SOURCES)


@pytest.mark.parametrize("champs, fichiers, motif", [
    ({}, {**SOURCES, "sources/note.txt:3": "Ligne"}, "absentes"),
    ({}, {**SOURCES, "ticket.md:1": "Autre texte"}, "ne reproduit pas"),
    ({"sources": {**SOURCES, "inventee.md:1": "x"}}, SOURCES, "inconnue"),
    ({"revue": Revue(synthese="s", corrections=["c"], questions=[], besoins_manquants=[])}, SOURCES, "favorable"),
    ({"statut": "À CORRIGER"}, SOURCES, "défavorable"),
    ({"statut": "À ARBITRER"}, SOURCES, "question ouverte"),
    ({"specification": Specification(exigences=[], ecartes=[])}, SOURCES, "rédigée"),
    ({"amendement_en_attente": "Changer le verbe."}, SOURCES, "point ouvert"),
])
def test_dossier_incoherent(champs, fichiers, motif):
    with pytest.raises(ValueError, match=motif):
        verifier_dossier(dossier(**champs), fichiers)


def test_comparer_sources_ignore_les_messages_du_demandeur():
    avant = {**SOURCES, "cadrage-v1:1": "x"}
    apres = {"ticket.md:1": "Changé", "sources/note.txt:3": "Nouvelle"}
    assert comparer_sources(avant, apres) == (["ticket.md:1"], ["sources/note.txt:2"], ["sources/note.txt:3"])

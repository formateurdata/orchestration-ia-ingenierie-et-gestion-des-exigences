import io
import json

import pytest

import verifier
from contrats import Revue
from donnees import SOURCES, dossier
from livrables import charger_reference, ecrire_version, rapport


@pytest.fixture
def atelier_chat(tmp_path):
    """Un dossier métier réel et un livrable du chat qui le cite."""
    projet = tmp_path / "metier"
    (projet / "sources").mkdir(parents=True)
    (projet / "ticket.md").write_text(SOURCES["ticket.md:1"] + "\n", encoding="utf-8")
    (projet / "sources" / "note.txt").write_text("# Note\n" + SOURCES["sources/note.txt:2"] + "\n", encoding="utf-8")
    essai = tmp_path / "essais" / "atelier-1"
    essai.mkdir(parents=True)
    sources = {**SOURCES, "sources/note.txt:1": "# Note"}
    return essai, lambda **champs: dossier(projet=str(projet), sources=sources, **champs)


def lancer_hook(monkeypatch, chemin):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(chemin)}})))
    return verifier.main([])


def test_rapport_matrice_et_attributs():
    texte = rapport(dossier(sources={**SOURCES, "sources/note.txt:3": "Ligne sans besoin."}))
    assert "| `ticket.md:1` | BES-001 | EXG-001 |" in texte
    assert "Obligation — doit · Catégorie — fonctionnelle" in texte and "Justification — " in texte
    assert "Lignes rattachées à aucun besoin — `sources/note.txt:3`." in texte


def test_hook_produit_le_markdown(monkeypatch, atelier_chat):
    essai, livrable = atelier_chat
    chemin = essai / "specification-v1.json"
    chemin.write_text(livrable().model_dump_json(), encoding="utf-8")
    assert lancer_hook(monkeypatch, chemin) == 0
    assert "**Statut — PROPOSÉE**" in (essai / "specification-v1.md").read_text(encoding="utf-8")


def test_hook_refuse_un_livrable_incoherent(monkeypatch, capsys, atelier_chat):
    essai, livrable = atelier_chat
    chemin = essai / "specification-v1.json"
    (essai / "specification-v1.md").write_text("ancienne version", encoding="utf-8")
    revue = Revue(synthese="s", corrections=["Préciser"], questions=[], besoins_manquants=[])
    chemin.write_text(livrable(revue=revue).model_dump_json(), encoding="utf-8")
    assert lancer_hook(monkeypatch, chemin) == 2
    assert "Livrable refusé" in capsys.readouterr().err
    assert not (essai / "specification-v1.md").exists()


def test_hook_verifie_la_revision(monkeypatch, atelier_chat):
    essai, livrable = atelier_chat
    (essai / "specification-v1.json").write_text(livrable().model_dump_json(), encoding="utf-8")
    renumerote = livrable(version=2).model_dump()
    renumerote["specification"]["exigences"][0]["id"] = "EXG-008"
    (essai / "specification-v2.json").write_text(json.dumps(renumerote, ensure_ascii=False), encoding="utf-8")
    assert lancer_hook(monkeypatch, essai / "specification-v2.json") == 2


def test_hook_ignore_les_autres_fichiers(monkeypatch, tmp_path):
    assert lancer_hook(monkeypatch, tmp_path / "essais" / "a" / "trace.md") == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("pas du JSON"))
    assert verifier.main([]) == 0


def test_ligne_de_commande(atelier_chat):
    essai, livrable = atelier_chat
    chemin = essai / "specification-v1.json"
    chemin.write_text(livrable().model_dump_json(), encoding="utf-8")
    assert verifier.main([str(chemin)]) == 0
    chemin.write_text(livrable(version=3).model_dump_json(), encoding="utf-8")
    assert verifier.main([str(chemin)]) == 1


def test_reference_exige_une_version_approuvee(tmp_path):
    ecrire_version(tmp_path, dossier())
    with pytest.raises(ValueError, match="Aucune version approuvée"):
        charger_reference(tmp_path)
    ecrire_version(tmp_path, dossier(version=2, statut="APPROUVÉE"))
    chemin, reference = charger_reference(tmp_path)
    assert reference.version == 2 and chemin.endswith("specification-v2.json")

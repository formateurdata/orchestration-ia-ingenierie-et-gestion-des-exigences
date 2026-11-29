import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from agents_claude import Equipe, Journal
from atelier import BudgetAtteint, BudgetSDK
from budget import compter_delegation
from contrats import Cadrage, CorrectionsCiblees, Revue
from donnees import CADRAGE, EXIGENCE, FAVORABLE, SOURCES, dossier, jouer
from livrables import charger
from verifier import controler


def test_budget_chat_par_ticket(tmp_path):
    def deleguer(i, ticket="a", role="relecteur"):
        evenement = {"tool_use_id": str(i), "tool_input": {"subagent_type": role, "prompt": f"Atelier: essais/{ticket}\nMission"}}
        try:
            compter_delegation(tmp_path, evenement)
            return True
        except BudgetAtteint:
            return False

    for ticket in ["a", "b"]:
        atelier = tmp_path / "essais" / ticket
        atelier.mkdir(parents=True)
        (atelier / "trace.md").touch()
    assert deleguer(0, role="analyste") and deleguer(0, role="analyste")
    assert deleguer(1, role="redacteur") and deleguer(2)
    assert not deleguer(3, role="analyste")
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(deleguer, range(4, 12))) == 2
    assert not deleguer(12) and deleguer(0, "b", "analyste")


def test_relance_sdk_reutilise_le_solde(tmp_path, monkeypatch):
    journal = Journal(tmp_path)
    equipe = Equipe(journal, "", budget=BudgetSDK(tmp_path, 0.10), budget_mission=0.09)
    montants = []

    async def simuler(options, message):
        montants.append(options.max_budget_usd)
        return SimpleNamespace(subtype="success", is_error=False, usage={}, model_usage={}, session_id="s",
                               result="", structured_output=CADRAGE.model_dump() if len(montants) == 2 else {},
                               total_cost_usd=0.04)

    monkeypatch.setattr(equipe, "session", simuler)
    assert asyncio.run(equipe.appeler("cadreur", "Cadrer", {}, Cadrage)) == CADRAGE
    assert montants == pytest.approx([0.09, 0.05])
    reprise = BudgetSDK(tmp_path)
    ident, somme = reprise.reserver(0.35)
    assert somme == pytest.approx(0.02)
    with pytest.raises(BudgetAtteint):
        reprise.mesurer(ident, None)
    with pytest.raises(BudgetAtteint):
        BudgetSDK(tmp_path).reserver(0.35)


def test_hydrater_json_compact(tmp_path):
    metier = tmp_path / "metier"
    (metier / "sources").mkdir(parents=True)
    (metier / "ticket.md").write_text(SOURCES["ticket.md:1"])
    (metier / "sources/note.txt").write_text("# Note\n" + SOURCES["sources/note.txt:2"])
    objet = dossier(projet=str(metier)).model_dump()
    del objet["sources"]
    objet["sources_demandeur"] = {"demandeur:1": "Accord"}
    chemin = tmp_path / "specification-v1.json"
    chemin.write_text(json.dumps(objet))
    assert controler(chemin).is_file()
    assert charger(chemin).sources == {**SOURCES, "sources/note.txt:1": "# Note", "demandeur:1": "Accord"}


def test_relecteur_recoit_les_sources_omises_par_la_redaction(tmp_path):
    sources = {**SOURCES, "sources/annexe.md:1": "Autre règle à examiner"}
    scenario = {"relecteur": [Revue(synthese="À revoir", corrections=["Préciser EXG-001"],
                                    questions=[], besoins_manquants=[]), FAVORABLE],
                "redacteur": [dossier().specification, CorrectionsCiblees(exigences=[EXIGENCE])]}
    code, equipe = jouer(tmp_path, ["/valider", "Non.", "/approuver"], sources=sources, scenario=scenario)
    assert code == 0
    messages = [c for role, c in equipe.contextes if role == "redacteur"]
    assert all("sources/annexe.md:1" not in c["sources"] for c in messages)
    assert "version_precedente" not in messages[1]
    assert all(c["sources"] == sources for role, c in equipe.contextes if role == "relecteur")


def test_parcours_delegations_sur_exemple(tmp_path, monkeypatch):
    import io
    import sys
    import verifier

    projet = tmp_path / "essais/demo"
    projet.mkdir(parents=True)
    (projet / "trace.md").touch()
    monkeypatch.setattr(verifier, "RACINE", tmp_path)
    roles = ["analyste", "redacteur", "relecteur", "redacteur", "relecteur", "relecteur"]
    codes = []
    for i, role in enumerate(roles):
        evenement = {"tool_use_id": str(i), "tool_input": {"subagent_type": role,
                     "prompt": "Atelier: essais/demo\nTravailler sur le dossier exemple."}}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(evenement)))
        codes.append(verifier.main(["--avant-delegation"]))
    assert codes == [0, 0, 0, 0, 0, 2]

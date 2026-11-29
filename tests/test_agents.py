import asyncio
import json

import pytest
from claude_agent_sdk import ResultMessage

import agents_claude
from agents_claude import ECHEC_STRUCTURE, Equipe, Journal, options_agent
from contrats import Cadrage
from donnees import CADRAGE


def resultat(**champs):
    base = dict(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1, session_id="s",
                total_cost_usd=0.01, usage={"input_tokens": 3, "output_tokens": 5},
                model_usage={"claude-haiku-5-5": {}})
    return ResultMessage(**{**base, **champs})


class ClientFactice:
    file = []
    echanges = []

    def __init__(self, options):
        self.options = options

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def query(self, texte):
        ClientFactice.echanges.append((self.options, json.loads(texte)))

    async def receive_response(self):
        yield ClientFactice.file.pop(0)


@pytest.fixture
def client(monkeypatch):
    ClientFactice.file, ClientFactice.echanges = [], []
    monkeypatch.setattr(agents_claude, "ClaudeSDKClient", ClientFactice)
    return ClientFactice


def appeler(tmp_path, verifier=None, structuree=True):
    journal = Journal(tmp_path)
    objet = asyncio.run(Equipe(journal, "conventions", structuree).appeler("cadreur", "Cadrer.", {}, Cadrage, verifier))
    return objet, journal


def test_options_lues_dans_la_fiche():
    options = options_agent("relecteur", {"type": "object"})
    assert options.model == "claude-sonnet-5-5" and options.effort == "high"
    assert options.system_prompt.startswith("# Relecteur") and options.setting_sources == [] and options.tools == []
    assert options.output_format == {"type": "json_schema", "schema": {"type": "object"}}


def test_sortie_structuree(tmp_path, client):
    client.file = [resultat(structured_output=CADRAGE.model_dump())]
    objet, journal = appeler(tmp_path)
    assert objet == CADRAGE and journal.cout == pytest.approx(0.01) and journal.refus == 0
    options, message = client.echanges[0]
    assert "$ref" not in json.dumps(options.output_format["schema"]) and "format" not in message


def test_relance_apres_echec_de_la_sortie_structuree(tmp_path, client):
    client.file = [resultat(subtype=ECHEC_STRUCTURE, is_error=True), resultat(structured_output=CADRAGE.model_dump())]
    objet, journal = appeler(tmp_path)
    assert objet == CADRAGE and journal.refus == 1
    assert "retour_du_pilote" in client.echanges[1][1]


def test_deux_refus_bloquent(tmp_path, client):
    client.file = [resultat(structured_output=CADRAGE.model_dump()) for _ in range(2)]

    def refuser(_):
        raise ValueError("Référence inconnue.")

    with pytest.raises(ValueError, match="Référence inconnue"):
        appeler(tmp_path, refuser)


def test_repli_en_texte(tmp_path, client):
    client.file = [resultat(result="```json\n" + CADRAGE.model_dump_json() + "\n```")]
    objet, _ = appeler(tmp_path, structuree=False)
    options, message = client.echanges[0]
    assert objet == CADRAGE and options.output_format is None and "format" in message


def test_ecart_de_modele_consigne(tmp_path, client):
    client.file = [resultat(structured_output=CADRAGE.model_dump(), model_usage={"claude-opus-5-5": {}})]
    _, journal = appeler(tmp_path)
    assert "écart de modèle" in journal.chemin.read_text(encoding="utf-8")


def test_erreur_d_api_sans_relance(tmp_path, client):
    client.file = [resultat(is_error=True, result="overloaded")]
    with pytest.raises(RuntimeError, match="overloaded"):
        appeler(tmp_path)
    assert len(client.echanges) == 1

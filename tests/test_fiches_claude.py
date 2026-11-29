import asyncio

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from agents_claude import RACINE, lire_fiche


def test_claude_code_decouvre_les_fiches_du_projet():
    """Le mode chat lit les mêmes fiches que le pilote. Aucun appel au modèle."""
    roles = ("orchestrateur", "cadreur", "analyste", "redacteur", "relecteur")
    attendus = {role: lire_fiche(role)[0]["model"] for role in roles}
    assert set(attendus.values()) == {"claude-opus-5-5"}

    async def decouvrir():
        options = ClaudeAgentOptions(cwd=RACINE, setting_sources=["project"], tools=[], strict_mcp_config=True,
                                     permission_mode="dontAsk")
        async with ClaudeSDKClient(options=options) as client:
            info = await client.get_server_info()
        return {a["name"]: a.get("model") for a in info["agents"]}

    decouverts = asyncio.run(decouvrir())
    assert {role: decouverts[role] for role in roles} == attendus

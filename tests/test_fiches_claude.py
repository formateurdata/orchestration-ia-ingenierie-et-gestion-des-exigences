import asyncio

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from agents_claude import RACINE, lire_fiche


def test_claude_code_decouvre_les_fiches_du_projet():
    """Le mode chat lit les mêmes fiches que le pilote. Aucun appel au modèle."""
    sonnet = "claude-sonnet-5-5"
    attendus = {
        "orchestrateur": (sonnet, "medium"),
        "analyste": (sonnet, "high"),
        "redacteur": (sonnet, "medium"),
        "relecteur": (sonnet, "high"),
        "cadreur": ("claude-haiku-5-5", "medium"),
    }
    for role, profil in attendus.items():
        meta, _ = lire_fiche(role)
        assert (meta["model"], meta["effort"]) == profil

    async def decouvrir():
        options = ClaudeAgentOptions(cwd=RACINE, setting_sources=["project"], tools=[], strict_mcp_config=True,
                                     permission_mode="dontAsk")
        async with ClaudeSDKClient(options=options) as client:
            info = await client.get_server_info()
        return {a["name"]: a.get("model") for a in info["agents"]}

    decouverts = asyncio.run(decouvrir())
    for role, (modele, _) in attendus.items():
        assert decouverts[role] == modele

"""Sessions Claude Agent SDK. Chaque mission reçoit sa fiche et un contrat de sortie."""
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from time import monotonic

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ResultMessage

from budget import BudgetSDK, BudgetAtteint, PLAFOND_MISSION_USD, montant
from contrats import schema_contraint

RACINE = Path(__file__).resolve().parent
ECHEC_STRUCTURE = "error_max_structured_output_retries"


def lire_fiche(role):
    """En-tête (clé: valeur) et consignes d'une fiche de .claude/agents, celle du chat."""
    fiche = RACINE / ".claude" / "agents" / f"{role}.md"
    if not fiche.is_file():
        raise FileNotFoundError(f"Fiche Claude introuvable : {fiche}")
    _, entete, consignes = fiche.read_text(encoding="utf-8").split("---", 2)
    meta = (ligne.split(":", 1) for ligne in entete.strip().splitlines() if ":" in ligne)
    return {cle.strip(): valeur.strip() for cle, valeur in meta}, consignes.strip()


def options_agent(role, schema=None):
    # Aucun réglage ni CLAUDE.md chargé : la session ne voit que la fiche et le message du pilote.
    meta, consignes = lire_fiche(role)
    return ClaudeAgentOptions(
        cwd=RACINE, setting_sources=[], system_prompt=consignes,
        model=meta["model"], effort=meta.get("effort"),
        tools=[], max_turns=4, strict_mcp_config=True, permission_mode="dontAsk",
        output_format={"type": "json_schema", "schema": schema} if schema else None,
    )


def texte_json(texte):
    brut = (texte or "").strip()
    if brut.startswith("```") and brut.endswith("```"):
        brut = brut.partition("\n")[2][:-3].strip()
    return brut


class Journal:
    def __init__(self, dossier):
        self.dossier = dossier
        self.chemin = dossier / "trace.md"
        self.chemin.write_text("# Trace de l'atelier\n", encoding="utf-8")
        self.tokens = Counter()
        self.cout = 0.0
        self.refus = 0

    def noter(self, acteur, action, details=None):
        heure = datetime.now().astimezone().isoformat(timespec="seconds")
        print(f"[{heure[11:19]}] {acteur} — {action}", flush=True)
        with self.chemin.open("a", encoding="utf-8") as flux:
            flux.write(f"\n- `{heure}` **{acteur}** — {action}\n")
            if details is not None:
                contenu = json.dumps(details, ensure_ascii=False, indent=2)
                flux.writelines("    " + ligne + "\n" for ligne in contenu.splitlines())


class Equipe:
    def __init__(self, journal, regles, sortie_structuree=True, budget=None, budget_mission=PLAFOND_MISSION_USD):
        self.journal = journal
        self.budget = budget or BudgetSDK(journal.dossier)
        self.budget_mission = montant(budget_mission)
        self.regles = regles
        self.sortie_structuree = sortie_structuree

    async def appeler(self, role, mission, contexte, contrat, verifier=None, schema=None):
        schema = schema or schema_contraint(contrat)
        attendu = lire_fiche(role)[0]["model"]
        disponible = self.budget_mission
        message = {"mission": mission, "conventions_du_projet": self.regles, "dossier": contexte}
        if self.sortie_structuree:
            message["consigne_sortie"] = "Livre ton résultat dans la sortie structurée demandée, en français."
        else:
            message["format"] = schema
            message["consigne_sortie"] = "Retourne uniquement un objet JSON conforme au schéma, en français."
        for tentative in range(2):
            brut = ""
            debut = monotonic()
            self.journal.noter(role, f"{mission} (fiche .claude/agents/{role}.md)")
            try:
                options = options_agent(role, schema if self.sortie_structuree else None)
                ident, options.max_budget_usd = self.budget.reserver(disponible)
                resultat = await self.session(options, message)
                self.budget.mesurer(ident, resultat.total_cost_usd)
                disponible -= resultat.total_cost_usd
                self.mesurer(role, resultat, attendu, monotonic() - debut)
                if resultat.subtype == "error_max_budget_usd":
                    raise BudgetAtteint("Limite de dépense atteinte pendant la mission.")
                if resultat.subtype == ECHEC_STRUCTURE:
                    raise ValueError("Aucune sortie structurée valide après les essais du SDK.")
                if resultat.is_error or resultat.subtype != "success":
                    raise RuntimeError(resultat.result or str(resultat.errors or resultat.subtype))
                if resultat.structured_output is not None:
                    brut = json.dumps(resultat.structured_output, ensure_ascii=False)
                    objet = contrat.model_validate(resultat.structured_output)
                else:
                    brut = texte_json(resultat.result)
                    objet = contrat.model_validate_json(brut)
                if verifier:
                    verifier(objet)
                self.journal.noter(role, "livraison contrôlée", objet.model_dump())
                return objet
            except ValueError as exc:
                self.journal.refus += 1
                self.journal.noter(role, f"livraison refusée : {exc}")
                if tentative:
                    raise
                message["retour_du_pilote"] = {"erreur": str(exc), "livraison_a_corriger": brut}

    async def session(self, options, message):
        async with ClaudeSDKClient(options=options) as client:
            await client.query(json.dumps(message, ensure_ascii=False, separators=(",", ":")))
            async for resultat in client.receive_response():
                if isinstance(resultat, ResultMessage):
                    return resultat
        raise RuntimeError("Session Claude terminée sans réponse finale.")

    def mesurer(self, role, resultat, attendu, duree):
        usage = {k: v for k, v in (resultat.usage or {}).items() if k.endswith("_tokens") and isinstance(v, int)}
        modeles = list(resultat.model_usage or {})
        self.journal.tokens.update(usage)
        self.journal.cout += resultat.total_cost_usd or 0.0
        self.journal.noter(role, f"réponse après {duree:.1f} s",
                           {"usage": usage, "cout_usd": resultat.total_cost_usd, "modeles": modeles,
                            "session": resultat.session_id})
        if modeles and not any(m.startswith(attendu) for m in modeles):
            self.journal.noter(role, f"écart de modèle : la fiche demande {attendu}, "
                                     f"la session a utilisé {', '.join(modeles)}")

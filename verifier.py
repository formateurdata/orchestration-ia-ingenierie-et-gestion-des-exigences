"""Contrôle d'un livrable JSON de l'atelier et production de sa version Markdown.

Hook PostToolUse du mode chat : Claude Code transmet l'appel Write ou Edit sur
l'entrée standard. Un refus sort en code 2 et son message revient à l'orchestrateur.
En ligne de commande : `uv run python verifier.py essais/<atelier>/specification-v1.json`.
"""
import json
import re
import sys
import sqlite3
from pathlib import Path

from budget import BudgetAtteint, compter_delegation
from contrats import Dossier, est_source_demandeur, verifier_dossier
from pieces_projet import importer
from livrables import RACINE, enregistrer
from livrables import charger, chemin_projet, ecrire_markdown, lire_dossier

LIVRABLE = re.compile(r"/essais/[^/]+/specification-v\d+\.json$")


def controler(chemin):
    chemin = Path(chemin).resolve()
    markdown = chemin.with_suffix(".md")
    markdown.unlink(missing_ok=True)  # pas de version Markdown pour un JSON refusé
    contenu = json.loads(chemin.read_text(encoding="utf-8"))
    if not isinstance(contenu, dict):
        raise ValueError("Objet JSON attendu.")
    compact = "sources_demandeur" in contenu
    if compact:
        messages = contenu.pop("sources_demandeur")
        if ("sources" in contenu or not isinstance(messages, dict)
                or not all(est_source_demandeur(k) for k in messages)):
            raise ValueError("sources_demandeur accepte uniquement les références des échanges métier.")
        contenu["sources"] = messages
    d = Dossier.model_validate(contenu)
    if chemin.name != f"specification-v{d.version}.json":
        raise ValueError(f"{chemin.name} contient la version {d.version}.")
    fichiers, _ = lire_dossier(chemin_projet(d.projet).resolve(strict=True))
    if compact:
        d.sources = {**fichiers, **d.sources}
    reference = charger(chemin_projet(d.reference)) if d.reference else None
    voisin = chemin.with_name(f"specification-v{d.version - 1}.json")
    verifier_dossier(d, fichiers, charger(voisin) if voisin.is_file() else reference)
    if compact:
        enregistrer(chemin, d.model_dump_json(indent=2) + "\n")
    return ecrire_markdown(markdown, d, reference)


def main(arguments):
    if arguments == ["--avant-delegation"]:
        try:
            compter_delegation(RACINE, json.load(sys.stdin))
        except (BudgetAtteint, ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
            print(exc, file=sys.stderr)
            return 2
        return 0
    if arguments:
        echecs = 0
        for argument in arguments:
            try:
                print(f"Conforme — {controler(argument)}")
            except (OSError, ValueError) as exc:
                echecs += 1
                print(f"{argument} — {exc}", file=sys.stderr)
        return 1 if echecs else 0
    try:
        chemin = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
    except ValueError:
        return 0
    fichier = Path(chemin).resolve()
    if fichier.is_relative_to(RACINE / "essais"):
        parties = fichier.relative_to(RACINE / "essais").parts
        if len(parties) == 3 and parties[1:] == ("dossier", "ticket.md"):
            try:
                importer(RACINE / "mon-projet" / "documents", fichier.parent)
            except (OSError, ValueError) as exc:
                print(f"Import impossible — {exc}", file=sys.stderr)
                return 2
            return 0
    if not LIVRABLE.search(Path(chemin).as_posix()):
        return 0
    try:
        controler(chemin)
    except (OSError, ValueError) as exc:
        print(f"Livrable refusé par le contrôle du projet ({chemin}) :\n{exc}\n"
              "Corrige le JSON. La version Markdown n'est produite qu'après un contrôle réussi.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

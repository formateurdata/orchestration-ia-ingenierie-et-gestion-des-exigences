"""Évaluation répétée de l'atelier sur un dossier dont les pièges sont connus.

Chaque passage appelle Claude et consomme des tokens. Le demandeur est simulé.
Par défaut, il valide le cadrage puis suspend au premier arbitrage : on mesure
l'analyse. Avec --complet, il répond par les décisions prévues dans le fichier
des attendus et approuve la version proposée.
"""
import argparse
import asyncio
import json
from datetime import datetime
from pathlib import Path

from agents_claude import Equipe, Journal
from atelier import atelier
from livrables import RACINE, charger, chemin_relatif, lire_dossier, numero

REPONSE_PAR_DEFAUT = "Ce point est hors périmètre pour cette version."


def questions_posees(d):
    yield from d.analyse.questions
    yield from d.decisions.values()
    yield from d.questions_ouvertes
    if d.revue:
        yield from d.revue.questions


def piege_trouve(piege, d):
    """Un piège est trouvé si une question, ou un besoin, cite toutes ses lignes."""
    lignes = set(piege["lignes"])
    if piege["attendu"] == "question":
        return any(lignes <= set(q.sources) for q in questions_posees(d))
    obligations = piege.get("obligations")
    return any(lignes <= set(b.sources) and (not obligations or b.obligation in obligations)
               for b in d.analyse.besoins)


class Demandeur:
    def __init__(self, pieges, complet):
        self.pieges = pieges
        self.complet = complet

    def __call__(self, invite, question=None):
        if question is None:
            if "/valider" in invite:
                return "/valider"
            return "/approuver" if self.complet else "/suspendre"
        if not self.complet:
            return "/suspendre"
        for piege in self.pieges:
            if piege.get("reponse") and set(piege["lignes"]) <= set(question.sources):
                return piege["reponse"]
        return REPONSE_PAR_DEFAUT


async def passage(sources, regles, projet, pieges, essai, complet, fabrique=Equipe, sortie_structuree=True):
    essai.mkdir(parents=True)
    journal = Journal(essai)
    try:
        code = await atelier(dict(sources), fabrique(journal, regles, sortie_structuree), journal,
                             Demandeur(pieges, complet), projet)
    except Exception as exc:  # un passage bloqué ne doit pas arrêter la série
        journal.noter("pilote", f"BLOQUÉ — {exc}")
        code = 1
    versions = sorted(essai.glob("specification-v*.json"), key=numero)
    d = charger(versions[-1]) if versions else None
    trouves = [p["id"] for p in pieges if d and piege_trouve(p, d)]
    return {"passage": essai.name, "code": code, "statut": d.statut if d else None,
            "pieges_trouves": trouves, "pieges_manques": [p["id"] for p in pieges if p["id"] not in trouves],
            "refus_du_pilote": journal.refus, "cout_usd": round(journal.cout, 4), "tokens": dict(journal.tokens)}


async def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--attendus", type=Path, default=RACINE / "evaluation" / "attendus-frais.json")
    cli.add_argument("--passages", type=int, default=3)
    cli.add_argument("--complet", action="store_true", help="joue aussi la rédaction, la relecture et l'approbation")
    cli.add_argument("--sortie", type=Path, default=Path.cwd() / "essais", help="dossier parent de la série")
    cli.add_argument("--sortie-texte", action="store_true", help="sans la sortie structurée du SDK")
    args = cli.parse_args()
    if args.passages < 1:
        cli.error("--passages doit valoir au moins 1.")
    attendus = json.loads(args.attendus.read_text(encoding="utf-8"))
    pieges = attendus["pieges"]
    projet = (args.attendus.parent / attendus["dossier"]).resolve(strict=True)
    sources, regles = lire_dossier(projet)
    serie = args.sortie.resolve() / f"evaluation-{datetime.now():%Y%m%d-%H%M%S}"
    resultats = []
    for k in range(1, args.passages + 1):
        r = await passage(sources, regles, chemin_relatif(projet), pieges, serie / f"passage-{k}", args.complet,
                          sortie_structuree=not args.sortie_texte)
        resultats.append(r)
        print(f"\nPassage {k} — {len(r['pieges_trouves'])}/{len(pieges)} pièges, statut {r['statut']}, "
              f"{r['refus_du_pilote']} refus du pilote, {r['cout_usd']} USD", flush=True)
    taux = {p["id"]: sum(p["id"] in r["pieges_trouves"] for r in resultats) / len(resultats) for p in pieges}
    bilan = {"attendus": chemin_relatif(args.attendus), "complet": args.complet, "taux_par_piege": taux,
             "passages": resultats}
    (serie / "resultats.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n" + "\n".join(f"{p['id']} — {taux[p['id']]:.0%} — {p['nature']}" for p in pieges))
    print(f"\nRésultats — {serie / 'resultats.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

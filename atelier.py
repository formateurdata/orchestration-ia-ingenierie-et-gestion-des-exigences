"""Atelier de spécification. Les statuts et les décisions humaines sont gérés localement."""
import argparse
import asyncio
from datetime import datetime
from pathlib import Path
import re
import sys
from uuid import uuid4

from budget import BudgetAtteint, BudgetSDK, PLAFOND_MISSION_USD, montant
from agents_claude import Equipe, Journal
from contrats import (Analyse, Cadrage, Dossier, Revue, Specification, est_source_demandeur, impact,
                      CorrectionsCiblees, schema_contraint, verifier_analyse, verifier_conservation, verifier_dossier,
                      verifier_retenus, verifier_revision, verifier_revue, verifier_spec)
from livrables import RACINE, charger, charger_reference, chemin_projet, chemin_relatif, ecrire_version, lire_dossier

# Mission fixe de chaque appel. Les points d'attention du cadrage la complètent sans la remplacer.
MISSIONS = {
    "cadreur": "Cadrer le ticket et répartir les missions.",
    "analyste": "Identifier tous les besoins du ticket et des pièces avec leurs lignes sources, "
                "et préparer les questions d'arbitrage nécessaires.",
    "complement": "Compléter l'analyse avec les éléments reçus. Conserver les besoins existants et leurs "
                  "identifiants, et ne lister que les questions encore à trancher.",
    "reprise": "Mettre à jour l'analyse de la version approuvée selon l'évolution du dossier. Conserver les "
               "besoins encore fondés et leurs identifiants, et ne lister que les questions à trancher.",
    "redacteur": "Rédiger les exigences avec leurs critères d'acceptation et leurs méthodes de vérification, "
                 "à partir des besoins, des décisions et des corrections du demandeur.",
    "relecteur": "Relire toute la spécification contre les sources et les décisions, dans les deux sens, "
                 "et signaler les écarts, les questions et les besoins manquants.",
}


def afficher(message):
    print(message, flush=True)


def saisir_terminal(invite, question=None):
    return input(invite)


def demander(invite, saisir, commandes, question=None):
    while True:
        texte = saisir(invite + "\n> ", question).strip()
        if texte == "/quitter":
            raise KeyboardInterrupt
        if texte.startswith('/') and texte not in commandes:
            afficher('Commande indisponible à cette étape.')
        elif texte:
            return texte


def prochain_dec(decisions, reserves=()):
    numeros = [int(cle[4:]) for cle in [*decisions, *reserves]]
    return f"DEC-{max(numeros, default=0) + 1:03}"


def arbitrer(questions, decisions, saisir, journal, reserves=()):
    for index, q in enumerate(questions):
        afficher(f"\nOrchestrateur — {q.question}\nSources : {', '.join(q.sources)}")
        reponse = demander("Ta décision métier, ou /suspendre pour laisser le point ouvert", saisir, {"/suspendre"}, q)
        if reponse == "/suspendre":
            journal.noter("demandeur", "arbitrage suspendu", q.model_dump())
            return questions[index:]
        ident = prochain_dec(decisions, reserves)
        decisions[ident] = {**q.model_dump(), "reponse": reponse}
        journal.noter("demandeur", ident, decisions[ident])
    return []


def nouvelles_questions(questions, decisions, journal):
    """Écarte une question qui porte sur les mêmes besoins et les mêmes lignes qu'une décision prise."""
    retenues = []
    for q in questions:
        cle = next((k for k, d in decisions.items()
                    if set(d["besoins"]) == set(q.besoins) and set(d["sources"]) == set(q.sources)), None)
        if cle:
            journal.noter("pilote", f"question déjà tranchée par {cle}, non reposée", q.model_dump())
        else:
            retenues.append(q)
    return retenues


def exigences_a_corriger(revue, precedente):
    if not revue or not revue.corrections or revue.questions or revue.besoins_manquants:
        return set()
    connues = {e.id for e in precedente.exigences}
    cibles = set()
    for motif in revue.corrections:
        ids = set(re.findall(r"\bEXG-\d{3}\b", motif))
        if not ids or not ids <= connues:
            return set()
        cibles.update(ids)
    return cibles


async def corriger_exigences(appeler, contexte, precedente, cibles, controler):
    exigences = [e for e in precedente.exigences if e.id in cibles]
    ids = {b for e in exigences for b in e.besoins}
    besoins = [b for b in contexte["analyse"]["besoins"] if b["id"] in ids]
    decisions = {k: d for k, d in contexte["decisions"].items() if ids.intersection(d["besoins"])}
    cles = {s for e in exigences for s in e.sources}
    cles.update(s for b in besoins for s in b["sources"])
    cles.update(s for d in decisions.values() for s in d["sources"])
    motifs = contexte["retour_relecture"]["corrections"]
    # Une correction peut justement signaler une pièce omise par le rédacteur.
    pieces = {k: v for k, v in contexte["sources"].items() if k in cles or any(k in m for m in motifs)}
    mission = "Corriger uniquement les exigences désignées en conservant leurs identifiants."
    message = {"exigences": [e.model_dump() for e in exigences], "corrections": motifs,
               "besoins": besoins, "decisions": decisions, "sources": pieces}

    def fusionner(retour):
        par_id = {e.id: e for e in retour.exigences}
        if set(par_id) != cibles or len(par_id) != len(retour.exigences):
            raise ValueError("La correction doit livrer exactement les identifiants demandés.")
        return Specification(exigences=[par_id.get(e.id, e) for e in precedente.exigences], ecartes=precedente.ecartes)

    retour = await appeler("redacteur", mission, message, CorrectionsCiblees,
                           lambda r: controler(fusionner(r)),
                           schema_contraint(CorrectionsCiblees, sources=pieces, besoins=ids, decisions=decisions))
    return fusionner(retour)


async def atelier(sources, equipe, journal, saisir=saisir_terminal, projet=".", reference=None):
    appeler = equipe.appeler
    fichiers = dict(sources)
    sources = dict(sources)
    chemin_ref, ref = reference or (None, None)
    debut = ref.version + 1 if ref else 1
    fin = debut + 2
    decisions, caduques, contexte, evol = {}, [], {"sources": sources}, None
    if ref:
        evol = impact(ref, fichiers)
        caduques = evol["decisions_caduques"]
        sources.update({k: v for k, v in ref.sources.items() if est_source_demandeur(k)})
        decisions = {k: x.model_dump() for k, x in ref.decisions.items() if k not in caduques}
        contexte["reference"] = {"version": ref.version, "analyse": ref.analyse.model_dump(),
                                 "specification": ref.specification.model_dump(), "evolution": evol}
        journal.noter("pilote", f"reprise de la version {ref.version} approuvée ({chemin_ref})", evol)
        afficher(f"\nÉvolution depuis la version {ref.version} approuvée\n"
                 f"Lignes modifiées — {', '.join(evol['lignes_modifiees']) or 'aucune'}\n"
                 f"Lignes retirées — {', '.join(evol['lignes_retirees']) or 'aucune'}\n"
                 f"Lignes ajoutées — {', '.join(evol['lignes_ajoutees']) or 'aucune'}\n"
                 f"Éléments touchés — {', '.join(evol['besoins_touches'] + evol['exigences_touchees']) or 'aucun'}\n"
                 f"Décisions à reprendre — {', '.join(caduques) or 'aucune'}")

    amendements = []
    while True:
        cadre = await appeler("cadreur", MISSIONS["cadreur"],
                              {**contexte, "amendements": {str(i): a for i, a in enumerate(amendements, 1)}},
                              Cadrage, lambda c: verifier_retenus(c, len(amendements)),
                              schema_contraint(Cadrage, amendements_retenus=range(1, len(amendements) + 1)))
        afficher(f"\n{cadre.objectif}\nPérimètre — {cadre.perimetre}\n"
                 f"Analyse — {cadre.mission_analyste}\nRédaction — {cadre.mission_redacteur}\n"
                 f"Relecture — {cadre.mission_relecteur}")
        for i, texte in enumerate(amendements, 1):
            afficher(f"Amendement {i} {'retenu' if i in cadre.amendements_retenus else 'non retenu'} — {texte}")
        avis = demander("/valider pour accepter le cadrage, ou écris un amendement (/quitter pour arrêter)", saisir, {"/valider"})
        if avis == "/valider":
            break
        amendements.append(avis)
        journal.noter("demandeur", "amendement du cadrage", avis)
    journal.noter("demandeur", "cadrage validé", {"amendements_retenus": cadre.amendements_retenus})
    # Seuls les amendements intégrés au cadrage validé deviennent des sources citables.
    sources.update({f"cadrage-v{debut}:{i}": amendements[i - 1] for i in sorted(cadre.amendements_retenus)})

    def base(points):
        return {"objectif": cadre.objectif, "perimetre": cadre.perimetre, "points_d_attention_du_cadrage": points,
                "sources": sources, "decisions": decisions}

    async def analyser(mission, complements, precedente, stables):
        def controler(a):
            verifier_analyse(a, sources)
            if precedente:
                verifier_conservation(a, precedente, stables)

        nouvelle = await appeler("analyste", mission, {**base(cadre.mission_analyste), **complements}, Analyse,
                                 controler, schema_contraint(Analyse, sources=sources))
        return nouvelle, nouvelles_questions(nouvelle.questions, decisions, journal)

    if ref and evol:
        stables = set(ref.sources) - set(evol["lignes_modifiees"]) - set(evol["lignes_retirees"])
        analyse, questions = await analyser(MISSIONS["reprise"], {"reference": contexte["reference"]}, ref.analyse, stables)
    else:
        analyse, questions = await analyser(MISSIONS["analyste"], {}, None, ())
    spec = Specification(exigences=[], ecartes=[])
    precedente = ref.specification if ref else spec
    revue = None
    versions = {}

    def livrer(version, statut, ouverts=(), amendement=None):
        d = Dossier(version=version, statut=statut, projet=projet, reference=chemin_ref, sources=sources,
                    cadrage=cadre, analyse=analyse, decisions=decisions, specification=spec, revue=revue,
                    questions_ouvertes=list(ouverts), amendement_en_attente=amendement)
        verifier_dossier(d, fichiers, versions.get(version - 1) or ref)
        versions[version] = d
        chemin = ecrire_version(journal.dossier, d, ref)
        journal.noter("pilote", f"{statut} — {chemin}")
        return chemin

    for version in range(debut, fin + 1):
        ouvertes = arbitrer(questions, decisions, saisir, journal, caduques)
        if ouvertes:
            livrer(version, "À ARBITRER", ouvertes)
            return 2
        ids = [b.id for b in analyse.besoins]
        cles = {s for b in analyse.besoins for s in b.sources}
        cles.update(s for d in decisions.values() for s in d["sources"])
        cles.update(s for e in precedente.exigences for s in e.sources)
        pieces_redaction = {k: v for k, v in sources.items() if k in cles or est_source_demandeur(k)}
        if revue:
            pieces_redaction.update({k: v for k, v in sources.items() if any(k in m for m in revue.corrections)})
        contexte_redaction = {**base(cadre.mission_redacteur), "sources": pieces_redaction, "analyse": analyse.model_dump(),
                              "version_precedente": precedente.model_dump() if precedente.exigences else None,
                              "retour_relecture": revue.model_dump() if revue else None,
                              "corrections_du_demandeur": {k: v for k, v in sources.items() if k.startswith("amendement-v")}}

        def controler(livraison):
            verifier_spec(livraison, analyse, sources, decisions)
            verifier_revision(livraison, precedente)

        cibles = exigences_a_corriger(revue, precedente)
        if cibles:
            spec = await corriger_exigences(appeler, contexte_redaction, precedente, cibles, controler)
        else:
            spec = await appeler("redacteur", MISSIONS["redacteur"], contexte_redaction, Specification, controler,
                                 schema_contraint(Specification, sources=pieces_redaction, besoins=ids, besoin=ids,
                                                  decisions=decisions, decision=decisions))
        revue = await appeler("relecteur", MISSIONS["relecteur"],
                              {**base(cadre.mission_relecteur), "analyse": analyse.model_dump(),
                               "specification": spec.model_dump()},
                              Revue, lambda r: verifier_revue(r, ids, sources),
                              schema_contraint(Revue, sources=sources, besoins=ids))
        precedente = spec
        questions = list(revue.questions)
        a_corriger = bool(revue.corrections or revue.besoins_manquants)
        statut = "À ARBITRER" if questions else "À CORRIGER" if a_corriger else "PROPOSÉE"
        chemin = livrer(version, statut, questions)
        afficher(f"\nAvis du relecteur — {revue.synthese}")
        if questions or a_corriger:
            for correction in revue.corrections:
                afficher("• " + correction)
            for signale in revue.besoins_manquants:
                afficher(f"• Besoin manquant — {signale.besoin} ({', '.join(signale.sources)})")
            if version == fin:
                return 2
            if revue.besoins_manquants:
                analyse, ajouts = await analyser(
                    MISSIONS["complement"],
                    {"analyse_precedente": analyse.model_dump(),
                     "besoins_signales_par_le_relecteur": [b.model_dump() for b in revue.besoins_manquants]},
                    analyse, set(sources))
                questions += ajouts
            continue
        afficher(chemin.read_text(encoding="utf-8").split("## Matrice de traçabilité")[0])
        avis = demander("Après lecture : /approuver, /suspendre, ou une correction du périmètre validé", saisir, {"/approuver", "/suspendre"})
        if avis == "/approuver":
            journal.noter("demandeur", f"approbation explicite de la version {version}")
            livrer(version, "APPROUVÉE")
            return 0
        if avis == "/suspendre":
            return 2
        ident = f"amendement-v{version}:1"
        sources[ident] = avis
        journal.noter("demandeur", f"amendement de la version {version}", avis)
        if version == fin:
            livrer(version, "À CORRIGER", amendement=avis)
            return 2
        # Une correction du demandeur peut ajouter un besoin : elle repasse par l'analyste.
        analyse, questions = await analyser(
            MISSIONS["complement"],
            {"analyse_precedente": analyse.model_dump(), "correction_du_demandeur": {ident: avis}},
            analyse, set(sources))
    return 2


async def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--projet", type=Path, help="dossier métier (par défaut : exemple, ou celui de la référence)")
    cli.add_argument("--sortie", type=Path, default=Path.cwd() / "essais", help="dossier parent des essais")
    cli.add_argument("--reprendre", type=Path, help="essai dont la dernière version approuvée sert de référence")
    cli.add_argument("--sortie-texte", action="store_true",
                     help="demande le JSON dans le texte de la réponse, sans la sortie structurée du SDK")
    cli.add_argument("--budget-usd", type=montant, help="enveloppe totale du ticket, reprises comprises (défaut 1 USD)")
    cli.add_argument("--budget-mission-usd", type=montant, default=PLAFOND_MISSION_USD,
                     help="enveloppe par mission, relance comprise (défaut 0,35 USD)")
    args = cli.parse_args()
    reference = charger_reference(args.reprendre.resolve(strict=True)) if args.reprendre else None
    projet = args.projet or (chemin_projet(reference[1].projet) if reference else RACINE / "exemple")
    projet = projet.resolve(strict=True)
    sources, regles = lire_dossier(projet)
    dossier = args.sortie.resolve() / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    dossier.mkdir(parents=True)
    journal = Journal(dossier)
    journal.noter("pilote", f"trace — {journal.chemin}",
                  {"projet": chemin_relatif(projet), "sources": sources, "conventions": regles})
    try:
        origine = dossier
        ancetre = reference
        visites = set()
        while ancetre:
            chemin, document = ancetre
            chemin = chemin_projet(chemin).resolve()
            if chemin in visites:
                raise ValueError("Cycle dans les versions de référence.")
            visites.add(chemin)
            origine = chemin.parent
            parent = document.reference
            ancetre = (parent, charger(chemin_projet(parent))) if parent else None
        budget = BudgetSDK(origine, args.budget_usd)
        equipe = Equipe(journal, regles, not args.sortie_texte, budget, args.budget_mission_usd)
        return await atelier(sources, equipe, journal,
                             projet=chemin_relatif(projet), reference=reference)
    except BudgetAtteint as exc:
        journal.noter("pilote", f"Atelier suspendu — {exc}")
        return 2
    except (KeyboardInterrupt, EOFError, asyncio.CancelledError):
        journal.noter("pilote", "atelier interrompu par le demandeur")
        return 2
    except Exception as exc:
        journal.noter("pilote", f"BLOQUÉ — {exc}")
        return 1
    finally:
        journal.noter("pilote", "consommation totale mesurée",
                      {**journal.tokens, "cout_usd": round(journal.cout, 4), "refus_du_pilote": journal.refus})


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))

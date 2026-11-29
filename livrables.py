"""Lecture du dossier métier et production des livrables. Aucun appel au modèle."""
from pathlib import Path

from contrats import Dossier, impact
from pieces_projet import selection

RACINE = Path(__file__).resolve().parent


def lire_dossier(projet):
    def contenu(chemin):
        if chemin.is_symlink() or not chemin.resolve().is_relative_to(projet):
            raise ValueError(f"Source extérieure au projet : {chemin}")
        if chemin.stat().st_size > 100_000:
            raise ValueError(f"Source trop longue pour ce premier essai : {chemin}")
        return chemin.read_text(encoding="utf-8-sig").strip()

    ticket = projet / "ticket.md"
    fichiers = [ticket]
    pieces = projet / "sources"
    if pieces.is_dir():
        fichiers += sorted(p for p in pieces.rglob("*") if p.is_file() and p.suffix.lower() in {".md", ".txt"}
                           and not any(part.startswith(".") for part in p.relative_to(pieces).parts))
    if (projet / "pieces" / "catalogue.md").is_file():
        fichiers += selection(projet)
    sources = {}
    for fichier in fichiers:
        lignes = contenu(fichier).splitlines()
        if fichier == ticket and not lignes:
            raise ValueError("Le ticket est vide.")
        for i, ligne in enumerate(lignes, 1):
            if ligne.strip():
                sources[f"{fichier.relative_to(projet).as_posix()}:{i}"] = ligne.strip()
    regles = projet / "CLAUDE.md"
    conventions = contenu(regles) if regles.is_file() else ""
    if len(conventions) + sum(len(k) + len(v) for k, v in sources.items()) > 65000:
        raise ValueError("Sélectionner un dossier de moins de 65 000 caractères pour cet atelier.")
    return sources, conventions


def chemin_projet(texte):
    chemin = Path(texte)
    return chemin if chemin.is_absolute() else RACINE / chemin


def chemin_relatif(chemin):
    chemin = Path(chemin).resolve()
    return chemin.relative_to(RACINE).as_posix() if chemin.is_relative_to(RACINE) else str(chemin)


def charger(chemin):
    return Dossier.model_validate_json(Path(chemin).read_text(encoding="utf-8"))


def numero(chemin):
    return int(Path(chemin).stem.rsplit("-v", 1)[1])


def charger_reference(essai):
    """Dernière version approuvée d'un essai, avec son chemin."""
    approuvees = [(c, charger(c)) for c in sorted(essai.glob("specification-v*.json"), key=numero)]
    approuvees = [(c, d) for c, d in approuvees if d.statut == "APPROUVÉE"]
    if not approuvees:
        raise ValueError(f"Aucune version approuvée dans {essai}")
    chemin, dossier = approuvees[-1]
    return chemin_relatif(chemin), dossier


def enregistrer(chemin, texte):
    temporaire = chemin.with_suffix(".tmp")
    temporaire.write_text(texte, encoding="utf-8")
    temporaire.replace(chemin)


def ecrire_version(essai, d, reference=None):
    base = essai / f"specification-v{d.version}"
    enregistrer(base.with_suffix(".json"), d.model_dump_json(indent=2) + "\n")
    return ecrire_markdown(base.with_suffix(".md"), d, reference)


def ecrire_markdown(chemin, d, reference=None):
    enregistrer(chemin, rapport(d, reference))
    return chemin


def liste(valeurs):
    return ", ".join(valeurs) or "—"


def evolution(d, reference):
    ev = impact(reference, d.sources)
    lignes = [f"## Évolution depuis la version {reference.version} approuvée", ""]
    lignes += [f"- Ligne modifiée — `{k}` : « {reference.sources[k]} » devient « {d.sources[k]} »"
               for k in ev["lignes_modifiees"]]
    lignes += [f"- Ligne retirée — `{k}` : « {reference.sources[k]} »" for k in ev["lignes_retirees"]]
    lignes += [f"- Ligne ajoutée — `{k}` : « {d.sources[k]} »" for k in ev["lignes_ajoutees"]]
    lignes += [f"- Éléments touchés de la version {reference.version} — "
               f"{liste(ev['besoins_touches'] + ev['exigences_touchees'])}",
               f"- Décisions caduques, à reprendre — {liste(ev['decisions_caduques'])}"]
    if d.specification.exigences:
        avant = {e.id: e for e in reference.specification.exigences}
        apres = {e.id: e for e in d.specification.exigences}
        modifiees = [k for k in sorted(avant.keys() & apres.keys())
                     if (avant[k].enonce, avant[k].critere) != (apres[k].enonce, apres[k].critere)]
        lignes += [f"- Exigences ajoutées — {liste(sorted(apres.keys() - avant.keys()))}",
                   f"- Exigences modifiées — {liste(modifiees)}",
                   f"- Exigences retirées — {liste(sorted(avant.keys() - apres.keys()))}"]
    retires = sorted({b.id for b in reference.analyse.besoins} - {b.id for b in d.analyse.besoins})
    lignes += [f"- Besoins retirés — {liste(retires)}", ""]
    return lignes


def matrice(d):
    par_source = {k: ([], []) for k in d.sources}
    for b in d.analyse.besoins:
        for s in b.sources:
            par_source.setdefault(s, ([], []))[0].append(b.id)
    for e in d.specification.exigences:
        for s in e.sources:
            par_source.setdefault(s, ([], []))[1].append(e.id)
    lignes = ["| Source | Besoins | Exigences |", "|---|---|---|"]
    lignes += [f"| `{k}` | {liste(bes)} | {liste(exg)} |" for k, (bes, exg) in par_source.items()]
    orphelines = [f"`{k}`" for k, (bes, _) in par_source.items()
                  if not bes and not d.sources.get(k, "").startswith("#")]
    return lignes + ["", f"Lignes rattachées à aucun besoin — {liste(orphelines)}."]


def rapport(d, reference=None):
    lignes = [f"# Spécification des exigences · version {d.version}", "", f"**Statut — {d.statut}**", "",
              d.cadrage.objectif, "", f"Périmètre — {d.cadrage.perimetre}", ""]
    if reference:
        lignes += evolution(d, reference)
    lignes += ["## Besoins", ""]
    lignes += [f"- **{b.id}** ({b.obligation}) {b.besoin} ({', '.join(b.sources)})" for b in d.analyse.besoins]
    lignes += ["", "## Décisions du demandeur", ""]
    if not d.decisions:
        lignes.append("Aucune décision complémentaire enregistrée.")
    lignes += [f"- **{cle}** — {x.question} **Décision** — {x.reponse} ({', '.join(x.besoins)})"
               for cle, x in d.decisions.items()]
    lignes += ["", "## Exigences et recette", ""]
    spec = d.specification
    if not (spec.exigences or spec.ecartes):
        lignes += ["Rédaction en attente.", ""]
    for e in spec.exigences:
        lignes += [f"### {e.id}", "", e.enonce, "",
                   f"- Obligation — {e.obligation} · Catégorie — {e.categorie}",
                   f"- Critère d’acceptation — {e.critere}", f"- Vérification — {e.verification}",
                   f"- Justification — {e.justification}", f"- Besoins — {', '.join(e.besoins)}",
                   f"- Sources — {', '.join(e.sources)}", f"- Décisions — {', '.join(e.decisions) or 'aucune'}", ""]
    lignes += [f"- Besoin écarté — {ecart.besoin}, {ecart.motif} ({ecart.decision})" for ecart in spec.ecartes]
    lignes += ["", "## Relecture et points ouverts", "", d.revue.synthese if d.revue else "Relecture en attente."]
    if d.revue:
        lignes += [f"- Correction demandée — {c}" for c in d.revue.corrections]
        lignes += [f"- Besoin manquant signalé — {b.besoin} ({', '.join(b.sources)})" for b in d.revue.besoins_manquants]
    lignes += [f"- À arbitrer — {q.question} ({', '.join(q.sources)})" for q in d.questions_ouvertes]
    if d.amendement_en_attente:
        lignes.append(f"- Correction du demandeur en attente — {d.amendement_en_attente}")
    lignes += ["", "## Matrice de traçabilité", ""] + matrice(d)
    lignes += ["", "## Sources du dossier", ""]
    lignes += [f"- `{k}` — {v}" for k, v in d.sources.items()]
    return "\n".join(lignes) + "\n"

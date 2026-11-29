"""Compteurs locaux par ticket. Les réservations précèdent les appels distants."""
import math
import sqlite3
from pathlib import Path

PLAFOND_TICKET_USD = 1.0
PLAFOND_MISSION_USD = 0.35
DELEGATIONS = 5


class BudgetAtteint(RuntimeError):
    pass


def montant(valeur):
    valeur = float(valeur)
    if not math.isfinite(valeur) or valeur <= 0:
        raise ValueError("Le budget doit être un montant positif et fini.")
    return valeur


class BudgetSDK:
    def __init__(self, dossier, plafond=None):
        self.chemin = Path(dossier) / "budget.sqlite"
        if plafond is not None:
            plafond = montant(plafond)
        with sqlite3.connect(self.chemin) as db:
            db.execute("CREATE TABLE IF NOT EXISTS ticket (id INTEGER PRIMARY KEY, plafond REAL)")
            db.execute("CREATE TABLE IF NOT EXISTS appels (montant REAL NOT NULL)")
            db.execute("INSERT OR IGNORE INTO ticket VALUES (1, ?)", (plafond or PLAFOND_TICKET_USD,))
            if plafond is not None:
                db.execute("UPDATE ticket SET plafond=? WHERE id=1", (plafond,))

    def reserver(self, enveloppe):
        with sqlite3.connect(self.chemin) as db:
            db.execute("BEGIN IMMEDIATE")
            solde, = db.execute("SELECT plafond - (SELECT COALESCE(SUM(montant), 0) FROM appels) FROM ticket").fetchone()
            somme = min(solde, enveloppe)
            if somme < 0.000001:
                raise BudgetAtteint("Budget du ticket ou de la mission épuisé.")
            ident = db.execute("INSERT INTO appels VALUES (?)", (somme,)).lastrowid
            return ident, somme

    def mesurer(self, ident, cout):
        if cout is None or not math.isfinite(cout) or cout < 0:
            raise BudgetAtteint("Coût indisponible. Réservation conservée et mission suspendue.")
        with sqlite3.connect(self.chemin) as db:
            db.execute("UPDATE appels SET montant=? WHERE rowid=?", (cout, ident))


def compter_delegation(racine, evenement):
    # Le répertoire de la trace identifie le ticket même après réouverture du chat.
    prompt = evenement["tool_input"].get("prompt", "")
    entete = prompt.splitlines()[0] if prompt else ""
    prefixe = "Atelier: essais/"
    nom = entete.removeprefix(prefixe).strip()
    if not entete.startswith(prefixe) or not nom or Path(nom).name != nom or nom in {".", ".."}:
        raise ValueError("Commence le prompt Agent par « Atelier: essais/<nom> » sur sa propre ligne.")
    dossier = (racine / "essais" / nom).resolve()
    if dossier.parent != (racine / "essais").resolve() or not (dossier / "trace.md").is_file():
        raise ValueError("Ouvre la trace du ticket dans essais/ avant de déléguer.")
    etat = racine / ".equipe-ia"
    etat.mkdir(exist_ok=True)
    with sqlite3.connect(etat / "delegations.sqlite") as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS appels (ticket TEXT, appel TEXT, UNIQUE(ticket, appel))")
        ident = evenement.get("tool_use_id")
        if ident and db.execute("SELECT 1 FROM appels WHERE ticket=? AND appel=?", (nom, ident)).fetchone():
            return
        total, = db.execute("SELECT COUNT(*) FROM appels WHERE ticket=?", (nom,)).fetchone()
        if total >= DELEGATIONS:
            raise BudgetAtteint("Cinq délégations consommées. Sauvegarde le brouillon et indique le travail restant.")
        role = evenement["tool_input"].get("subagent_type")
        necessaires = {"analyste": 3, "redacteur": 2, "relecteur": 1}.get(role, 1)
        if total + necessaires > DELEGATIONS:
            raise BudgetAtteint("Solde insuffisant pour terminer la rédaction et la revue. Sauvegarde le brouillon.")
        db.execute("INSERT INTO appels VALUES (?, ?)", (nom, ident))

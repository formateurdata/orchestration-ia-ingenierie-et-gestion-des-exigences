"""Prépare un instantané consultable des documents métier pour un ticket du chat."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def pages(chemin):
    suffixe = chemin.suffix.lower()
    if suffixe == ".pdf":
        commande = shutil.which("pdftotext")
        if not commande:
            raise ValueError("pdftotext (Poppler) est nécessaire pour lire les PDF.")
        resultat = subprocess.run([commande, "-layout", "-enc", "UTF-8", str(chemin), "-"],
                                  capture_output=True, timeout=120)
        if resultat.returncode:
            raise ValueError("PDF illisible ou protégé.")
        return resultat.stdout.decode("utf-8").removesuffix("\f").split("\f")
    if suffixe == ".docx":
        with ZipFile(chemin) as archive:
            doc = ElementTree.fromstring(archive.read("word/document.xml"))
        lignes = ["".join(t.text or "" for t in p.iter(WORD + "t")) for p in doc.iter(WORD + "p")]
        return ["\n".join(lignes)]
    return [chemin.read_text(encoding="utf-8-sig")]


def importer(documents, dossier):
    """Publie l'ensemble des extraits et de leurs provenances en une seule opération."""
    destination = dossier / "pieces"
    if destination.is_dir():
        return
    with tempfile.TemporaryDirectory(dir=dossier) as travail:
        sortie = Path(travail) / "pieces"
        sortie.mkdir()
        catalogue = []
        n = 0
        for chemin in sorted(documents.rglob("*")):
            relatif = chemin.relative_to(documents)
            if any(p.startswith((".", "~$")) for p in relatif.parts) or not chemin.is_file():
                continue
            if chemin.is_symlink() or not chemin.resolve().is_relative_to(documents.resolve()):
                catalogue.append(f"{relatif} — lien ignoré")
                continue
            if chemin.suffix.lower() not in {".pdf", ".docx", ".md", ".txt"}:
                catalogue.append(f"{relatif} — format non pris en charge")
                continue
            try:
                contenu = pages(chemin)
            except (OSError, ValueError, KeyError, BadZipFile, ElementTree.ParseError, subprocess.TimeoutExpired) as exc:
                catalogue.append(f"{relatif} — lecture impossible — {exc}")
                continue
            for page, texte in enumerate(contenu, 1):
                origine = str(relatif)
                if chemin.suffix.lower() == ".pdf":
                    origine += f" · page {page}"
                if not texte.strip():
                    catalogue.append(f"{origine} — aucun texte extrait")
                    continue
                # Découpage de longueur bornée, de préférence entre deux lignes.
                while texte.strip():
                    fin = len(texte)
                    if fin > 3500:
                        coupure = texte.rfind("\n", 1, 3501)
                        fin = coupure + 1 if coupure > 0 else 3500
                    bloc, texte = texte[:fin].strip(), texte[fin:]
                    if bloc:
                        n += 1
                        nom = f"piece-{n:05}.txt"
                        (sortie / nom).write_text(f"# {origine}\n{bloc}\n", encoding="utf-8")
                        catalogue.append(f"{nom} — {origine}")
        (sortie / "catalogue.md").write_text("\n".join(catalogue) or "Aucun document disponible.", encoding="utf-8")
        sortie.rename(destination)


def selection(dossier):
    chemin = dossier / "selection.json"
    if not chemin.is_file():
        raise ValueError("Crée selection.json avec la liste des blocs retenus pour ce ticket.")
    noms = json.loads(chemin.read_text(encoding="utf-8"))
    if not isinstance(noms, list) or not all(isinstance(n, str) for n in noms):
        raise ValueError("selection.json doit contenir une liste de noms de pièces.")
    connues = {p.name: p for p in (dossier / "pieces").glob("piece-*.txt")}
    if len(set(noms)) != len(noms) or not set(noms) <= connues.keys():
        raise ValueError("Sélection dupliquée ou pièce inconnue.")
    return [connues[n] for n in noms]

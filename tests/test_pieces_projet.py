import io
import json
import shutil
from zipfile import ZipFile

import pytest

import verifier
from livrables import lire_dossier


def envoyer_ticket(racine, atelier, monkeypatch):
    dossier = racine / "essais" / atelier / "dossier"
    dossier.mkdir(parents=True, exist_ok=True)
    ticket = dossier / "ticket.md"
    ticket.write_text("Qui valide une demande ?", encoding="utf-8")
    monkeypatch.setattr(verifier, "RACINE", racine)
    evenement = {"tool_input": {"file_path": str(ticket)}}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(evenement)))
    assert verifier.main([]) == 0
    return dossier


def test_tickets_independants_et_sources_word(tmp_path, monkeypatch):
    documents = tmp_path / "mon-projet/documents"
    documents.mkdir(parents=True)
    with ZipFile(documents / "procedure.docx", "w") as archive:
        archive.writestr("word/document.xml", """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Le responsable valide.</w:t></w:r></w:p></w:body></w:document>""")
    premier = envoyer_ticket(tmp_path, "premier", monkeypatch)
    (premier / "selection.json").write_text('["piece-00001.txt"]')
    sources, _ = lire_dossier(premier)
    assert sources["pieces/piece-00001.txt:1"] == "# procedure.docx"
    assert sources["pieces/piece-00001.txt:2"] == "Le responsable valide."
    (documents / "avenant.txt").write_text("Le directeur valide.")
    second = envoyer_ticket(tmp_path, "second", monkeypatch)
    assert "avenant.txt" in (second / "pieces/catalogue.md").read_text()
    assert lire_dossier(premier)[0] == sources
    (second / "selection.json").write_text('["../ticket.md"]')
    with pytest.raises(ValueError, match="inconnue"):
        lire_dossier(second)


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="Poppler requis")
def test_import_pdf_conserve_page_et_texte(tmp_path, monkeypatch):
    documents = tmp_path / "mon-projet/documents"
    documents.mkdir(parents=True)
    contenu = b"BT /F1 12 Tf 12 60 Td (Accord requis) Tj ET"
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(contenu) + contenu + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    positions = []
    for index, objet in enumerate(objets, 1):
        positions.append(len(pdf))
        pdf.extend(b"%d 0 obj\n" % index + objet + b"\nendobj\n")
    debut = len(pdf)
    pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for position in positions:
        pdf.extend(b"%010d 00000 n \n" % position)
    pdf.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % debut)
    (documents / "regle.pdf").write_bytes(pdf)
    dossier = envoyer_ticket(tmp_path, "pdf", monkeypatch)
    (dossier / "selection.json").write_text('["piece-00001.txt"]')
    sources, _ = lire_dossier(dossier)
    assert sources["pieces/piece-00001.txt:1"] == "# regle.pdf · page 1"
    assert sources["pieces/piece-00001.txt:2"] == "Accord requis"

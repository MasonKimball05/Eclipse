# Looking a compound up in PubChem, the US National Library of Medicine's open list of them: by its name, or by a SMILES code.
# Only when you press Look Up, and only what you typed is sent, with no cookies. What comes back is read as a molecule file
# (molecule.py), and never trusted to be one.

import json
import re

from PyQt6.QtCore import QUrl, QUrlQuery
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import molecule
from .refused import Refused

HOST = "https://pubchem.ncbi.nlm.nih.gov"
LARGEST = 5_000_000
# (the letters a SMILES can have outside its brackets, and something no name of only those would: a bond, a branch or a ring)
_SMILES = re.compile(r"(?=.*(?:[=#()\[\]]|[bcnops]\d))(?:\[[A-Za-z0-9@+\-:*]{1,20}\]|Br|Cl|[BCNOPSFIbcnops]|[()=#$:/\\.%\-+*\d])+")


def page(cid) -> str:
    return f"{HOST}/compound/{cid}" if type(cid) is int and cid > 0 else ""


def is_smiles(typed) -> bool:
    """CC(=O)O or c1ccccc1, not a name: a name has letters in it that no SMILES does. (CCO is ethanol; CCCP and ATP are names.)"""
    return bool(_SMILES.fullmatch(typed) or re.fullmatch(r"[CNO]*CC[CNO]*", typed) and len(typed) > 2)


def read(sdf) -> tuple[dict, int]:
    """(the molecule, its number) in what came back."""
    record = molecule.from_molfile(sdf)
    found = re.search(r"> <PUBCHEM_COMPOUND_CID>\s+(\d{1,12})", sdf)
    return record, int(found[1]) if found else 0


class Lookup:
    """One at a time: another stops the one before."""

    def __init__(self, parent):
        self.net = QNetworkAccessManager(parent)
        self.reply = None

    def stop(self):
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()

    def find(self, typed, done):
        """done({"title", "cid", "record"}, "") or done(None, why not)."""
        self.stop()
        typed = " ".join(typed.split())[:2000]
        by = "smiles" if is_smiles(typed) else "name"

        def got(body, why):
            if body is None:
                done(None, why)
                return
            try:
                record, cid = read(body.decode(errors="replace"))
            except Refused as wrong:
                done(None, str(wrong))
                return
            if not cid or by == "name":  # (called what you call it: PubChem's own name for ATP is 5'-Atp)
                done({"title": typed[:120], "cid": cid, "record": record}, "")
                return
            # (from its code, it has no name yet: what's PubChem's?)
            self._ask(f"compound/cid/{cid}/property/Title/JSON", None,
                      lambda said, _why: done({"title": _title(said) or typed[:120], "cid": cid, "record": record}, ""))
        self._ask(f"compound/{by}/SDF?record_type=2d", {by: typed}, got)

    def _ask(self, path, form, then):
        request = QNetworkRequest(QUrl(f"{HOST}/rest/pug/{path}"))
        request.setTransferTimeout(20_000)
        for control in (QNetworkRequest.Attribute.CookieLoadControlAttribute, QNetworkRequest.Attribute.CookieSaveControlAttribute):
            request.setAttribute(control, QNetworkRequest.LoadControl.Manual)
        if form is None:
            reply = self.net.get(request)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/x-www-form-urlencoded")
            query = QUrlQuery()
            for key, value in form.items():
                query.addQueryItem(key, bytes(QUrl.toPercentEncoding(value)).decode())  # (a + in a name is a plus)
            reply = self.net.post(request, query.query(QUrl.ComponentFormattingOption.FullyEncoded).encode())
        self.reply = reply
        reply.downloadProgress.connect(lambda n, _all: n > LARGEST and reply.abort())

        def finished():
            reply.deleteLater()
            if self.reply is not reply:
                return  # (stopped, or another was asked for)
            self.reply = None
            error = reply.error()
            if error == QNetworkReply.NetworkError.NoError:
                then(bytes(reply.readAll()), "")
            else:
                missing = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) in (400, 404)
                then(None, "PubChem has no compound by that name" if missing else "PubChem didn't answer. Try again in a moment")
        reply.finished.connect(finished)


SHORT = {**{word.capitalize(): word for word in ("ATP", "ADP", "AMP", "GTP", "GDP", "GMP", "CTP", "CDP", "CMP", "UTP", "UDP", "UMP", "TTP", "TDP", "TMP",
                                                  "NAD", "NADH", "NADP", "NADPH", "FAD", "FADH2", "FMN", "DNA", "RNA", "EDTA", "GABA", "DMSO")},
         "Camp": "cAMP", "Cgmp": "cGMP", "Coa": "CoA"}  # (PubChem writes "5'-Atp")


def _title(body) -> str:
    return re.sub(r"[A-Za-z0-9]+", lambda word: SHORT.get(word[0], word[0]), _said(body))


def _said(body) -> str:
    try:
        return " ".join(str(json.loads(body)["PropertyTable"]["Properties"][0]["Title"]).split())[:120]
    except (TypeError, ValueError, KeyError, IndexError, RecursionError):
        return ""

# Moons with no page in them: Eclipse asks for what they show itself, and draws it. A page takes 125 MB or more
# whatever its piece; these take next to nothing, so they can always be live.
#
#   StatusPage     a service's status page (the ones Statuspage runs, and others that answer the same way)
#   GitHubChecks   a pull request's checks, or a repo's latest commit's, through the GitHub CLI (as github_status.py)
#   Weather        a place's, from Open-Meteo (free for apps that are, with credit: it's in the Moon's menu)
#   Timer, Clock   worked out here
#   Eclipse        the next solar eclipse, from the list in eclipse_days.py
#   Countdown      the days till one you say, or till a Constellation's due
#
# Each is a Kind (moon_kinds.py) that says what it shows as a `face`, a few words and rows, and Drawn draws every one of
# them the same way, at any size. To add one: subclass Asking (it asks something now and then) or Native (it doesn't),
# give it clean(), face() and maybe offers(), and put it in NATIVE. (moon_yours.py has the ones of what's yours: a note, your
# downloads, your next event.)

import datetime
import json
import math
import re
import time
from zoneinfo import ZoneInfo

import qtawesome as qta
from PyQt6 import sip
from PyQt6.QtCore import QLocale, QPointF, QProcess, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal, QUrl, QUrlQuery
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QApplication, QWidget

from . import days, eclipse_days, moon_sky
from .answers import find_zone
from .downloads import find_tool
from .github_status import FIELDS, GH_TIMEOUT_MS, checks, github_pull
from .live_folders import github_repo
from .moon_kinds import SAVING, Kind
from .prompts import ask_text
from .timefmt import portable

WIDE = 230  # (at full size)
PAD = 12
TEXT_SIZE = 13  # (a note's words)
CUT = "…  Double-click for the rest"
PICTURE = 58  # (as much of its right as the picture of the Sun takes)
TONES = {"good": "#3ecf7a", "bad": "#ff6b6e", "busy": "#f7b955", "plain": "#ffffff", "quiet": "#a3a3ad"}
MARKS = {"good": "ph.check-circle-fill", "bad": "ph.x-circle-fill", "busy": "ph.circle-dashed", "quiet": "ph.dots-three-circle"}
SAID = {"good": "passed", "bad": "failed", "busy": "running", "quiet": ""}  # (a row with only its mark, said aloud)
MOST_BYTES = 4_000_000
BOUNCE_MS = 1000  # (the Dock icon, once: with no end to it, it bounces till you come back)
MOST_BACKOFF = 4  # (failing: 2, 4, 8, 16 times as long between tries)


# --- Drawing ---------------------------------------------------------------------------------------------------------

class Drawn(QWidget):
    """Draws a face: {"icon", "title", "big", "tone", "small", "rows": [(tone, name, value)], "done": 0 to 1};
    a note's "text", in place of all but the title;
    and an eclipse's "where", another small line, and "sky", (its kind, how near it is) for the picture."""

    def __init__(self):
        super().__init__()
        self.face = {}
        self.bare = False  # (without its title: there's something over it)

    def set_bare(self, on):
        if on != self.bare:
            self.bare = on
            self.update()

    def set_face(self, face):
        if face == self.face:
            return False
        self.face = face
        said = [face.get("title", ""), face.get("big", ""), face.get("small", ""), face.get("where", ""),
                face.get("text", "")]
        said += [": ".join(part for part in (name, value or SAID.get(tone)) if part) for tone, name, value in face.get("rows", [])]
        self.setAccessibleName(". ".join(part for part in said if part))
        self.update()
        return True

    def tall(self) -> int:
        face = self.face
        if "text" in face:
            return round(PAD + 22 + max(self.lines_height(), 17) + PAD - 2)
        rows = len(face.get("rows", []))
        return round(PAD + 16 + 4 + 32 + (17 if face.get("small") else 0)
                     + (17 if face.get("where") else 0) + (6 + 19 * rows if rows else 0)
                     + (10 if "done" in face else 0) + PAD - 2)

    def lines_height(self) -> float:
        return self._lines(self.face["text"]).size().height()

    def _lines(self, text) -> QTextDocument:
        """A note's, in lines as wide as it is."""
        document = QTextDocument()
        document.setDocumentMargin(0)
        document.setDefaultFont(self._font(TEXT_SIZE))
        document.setPlainText(text)
        document.setTextWidth(WIDE - 2 * PAD)
        return document

    @staticmethod
    def _font(size, weight=QFont.Weight.Normal):
        font = QFont(QApplication.font())
        font.setPixelSize(size)
        font.setWeight(weight)
        return font

    def _text(self, painter, x, y, width, height, text, size, color, weight=QFont.Weight.Normal, right=False, least=0):
        """One line of it, drawn smaller (as far as `least`) and then cut short to fit."""
        font = self._font(size, weight)
        while least and size > least and QFontMetricsF(font).horizontalAdvance(text) > width:
            size -= 1
            font = self._font(size, weight)
        painter.setFont(font)
        painter.setPen(QColor(color))
        text = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, width)
        painter.drawText(QRectF(x, y, width, height), Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine |
                         (Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft), text)
        return QFontMetricsF(font).horizontalAdvance(text)

    def paintEvent(self, _event):
        face = self.face
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        painter.fillRect(self.rect(), QColor("#1c1c1f"))
        if not face:
            return
        painter.scale(self.width() / WIDE, self.width() / WIDE)
        wide, y = WIDE - 2 * PAD, PAD
        room = wide
        if "sky" in face:
            room -= PICTURE
            moon_sky.paint(painter, QPointF(WIDE - PAD - 21, PAD + 25), 16, *face["sky"])
        if not self.bare:
            qta.icon(face["icon"], color=TONES["quiet"]).paint(painter, QRect(PAD, y, 16, 16))
            self._text(painter, PAD + 22, y, room - 22, 16, face["title"], 12, "#c9c9d1", QFont.Weight.DemiBold)
        if "text" in face:
            words = self._lines(face["text"])
            room = self.height() * WIDE / self.width()  # (a Moon's only so tall, whatever's in it)
            if self.tall() > room + 2:
                self._text(painter, PAD, round(room) - 24, wide, 17, CUT, 11, TONES["quiet"])
                first = words.firstBlock()  # (its size asked for first: that's what lays it out, and it has no lines till then)
                line = max(words.documentLayout().blockBoundingRect(first).height() / max(first.layout().lineCount(), 1), 1)
                painter.setClipRect(QRectF(0, 0, WIDE, y + 22 + (room - 28 - y - 22) // line * line))  # (whole lines)
            painter.translate(PAD, y + 22)
            color = QTextCharFormat()
            color.setForeground(QColor("#ececf0" if face["tone"] == "plain" else TONES["quiet"]))
            cursor = QTextCursor(words)
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.mergeCharFormat(color)
            words.drawContents(painter)
            painter.end()
            return
        y += 20
        self._text(painter, PAD, y, room, 32, face["big"], 25, TONES[face.get("tone", "plain")], QFont.Weight.DemiBold,
                   least=14)
        y += 32
        if face.get("small"):
            self._text(painter, PAD, y, wide, 17, face["small"], 11, TONES["quiet"])
            y += 17
        if face.get("where"):
            self._text(painter, PAD, y, wide, 17, face["where"], 11, TONES["quiet"], least=9)
            y += 17
        if face.get("rows"):
            y += 6
        for tone, name, value in face.get("rows", []):
            mark = 20 if tone in MARKS else 0  # (a plain line has none)
            if mark:
                qta.icon(MARKS[tone], color=TONES[tone]).paint(painter, QRect(PAD, y + 2, 14, 14))
            used = self._text(painter, PAD + 100, y, wide - 100, 19, value, 11, TONES["quiet"], right=True) if value else 0
            self._text(painter, PAD + mark, y, wide - mark - (used + 8 if used else 0), 19, name, 12, "#ececf0")
            y += 19
        if "done" in face:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 36))
            painter.drawRoundedRect(QRectF(PAD, y + 5, wide, 4), 2, 2)
            painter.setBrush(QColor(TONES[face["tone"]] if face.get("tone", "plain") != "plain" else "#8b7cf6"))
            painter.drawRoundedRect(QRectF(PAD, y + 5, max(wide * min(max(face["done"], 0), 1), 4), 4), 2, 2)
        painter.end()


class Native(Kind):
    """What's in it is drawn here, with no page."""

    PAGE = False
    SCALES = (0.45, 3.5)
    OFFER = ""  # (what the button says that swaps a piece of a page for one of these)
    SAME = False  # it shows what the piece did (so it's offered as soon as that's picked)
    drawn = pyqtSignal()  # (it looks different)
    on_card = False  # it's drawn on the start page's card, being hidden: a click there brings it out
    SURE = True   # offers() can tell by the address alone (or else prepare() has to have managed it once)

    def __init__(self, browser, what, parent):
        super().__init__(browser, what, parent)
        self.widget = Drawn()
        self.show_face()

    @classmethod
    def offers(cls, url, text="") -> dict | None:
        """What one of these about the page at `url` would be (`text`: of the piece of it that was picked), or None."""
        return None

    @classmethod
    def prepare(cls, browser, what, done):
        """Find out what's still needed to make one, then done(what, title), or done(None, why it can't be)."""
        done(what, cls.title(what))

    @staticmethod
    def title(what) -> str:
        return ""

    def face(self) -> dict:
        return {}

    def set_name(self, name):
        super().set_name(name)
        self.show_face()

    def show_face(self):
        tall = self.widget.tall()
        if self.widget.set_face({**self.face(), **({"title": self.name} if self.name else {})}):
            if self.widget.tall() != tall:
                self.changed.emit()
            self.drawn.emit()

    def size(self):
        return QSize(WIDE, self.widget.tall())


# --- Asking for things -----------------------------------------------------------------------------------------------

def ask_json(browser, url, done) -> QNetworkReply | None:
    """done(what `url` answers, None), or done(None, why not). Only ever over HTTPS (or from this computer)."""
    address = QUrl(url)
    if address.scheme() != "https" and address.host() not in ("127.0.0.1", "localhost"):
        done(None, "it isn't a secure address")
        return None
    feature = browser.feature("moons")
    if feature.net is None:
        feature.net = QNetworkAccessManager(browser)
        feature.net.setAutoDeleteReplies(False)
    request = QNetworkRequest(address)
    request.setTransferTimeout(15_000)
    request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
    request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute, QNetworkRequest.LoadControl.Manual)
    request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute, QNetworkRequest.LoadControl.Manual)
    reply = feature.net.get(request)
    reply.downloadProgress.connect(lambda got, _all: got > MOST_BYTES and reply.abort())

    def finished():
        if sip.isdeleted(reply) or sip.isdeleted(browser):
            return
        fine = reply.error() == QNetworkReply.NetworkError.NoError
        body = bytes(reply.readAll()) if fine else b""
        reply.deleteLater()
        try:
            data = json.loads(body) if fine else None
        except ValueError:
            data = None
        if data is None:
            done(None, "it didn't answer" if not fine else "it answered with something else")
        else:
            done(data, None)
    reply.finished.connect(finished)
    return reply


def ask_gh(parent, args, done) -> QProcess | None:
    """done(what the GitHub CLI answers, None), or done(None, why not)."""
    gh = find_tool("gh")
    if gh is None:
        done(None, "it needs the GitHub CLI (gh)")
        return None
    process = QProcess(parent)

    def finished(code, _status=None):
        if sip.isdeleted(process) or sip.isdeleted(parent):
            return
        said = bytes(process.readAllStandardError()).decode(errors="replace")
        output = bytes(process.readAllStandardOutput()).decode(errors="replace")
        process.deleteLater()
        try:
            data = json.loads(output) if code == 0 else None
        except ValueError:
            data = None
        if data is None:
            done(None, "sign in first: gh auth login" if "auth login" in said else "GitHub didn't answer")
        else:
            done(data, None)
    process.finished.connect(finished)
    process.errorOccurred.connect(
        lambda error: finished(1) if error == QProcess.ProcessError.FailedToStart else None)
    QTimer(process, singleShot=True, interval=GH_TIMEOUT_MS, timeout=process.kill).start()
    process.start(gh, args)
    return process


class Asking(Native):
    """One that asks something, again and again. ask(done) asks; read(data) keeps what's shown, and says False if it
    makes no sense."""

    EVERY = 60  # seconds

    def __init__(self, browser, what, parent):
        self.known = None    # (what it last said, as read() kept it)
        self.asked = 0.0     # (when it last answered)
        self.why = ""        # (why it didn't, the last time)
        self._fails = 0
        self._job = None
        self._on = False
        super().__init__(browser, what, parent)
        self._timer = QTimer(self, singleShot=True, timeout=self.poll)

    def outcome(self) -> tuple[str, str | None] | None:
        """What Kind.says is told: what to compare, and how to put it. (Not the face, which says when it couldn't ask.)"""
        return None

    def _say(self):
        said = self.outcome()
        if said is not None:
            self.says.emit(*said)

    def tell(self, on):
        if on and self.known is not None:
            self._say()

    def ask(self, done):
        raise NotImplementedError

    def read(self, data):
        raise NotImplementedError

    def every(self) -> float:
        return self.EVERY

    def start(self):
        self._on = True
        self.noted.emit("" if self.known is not None else "Loading…")
        self.poll()

    def stop(self):
        self._on = False
        self._timer.stop()
        job, self._job = self._job, None
        if job is not None and not sip.isdeleted(job):
            job.kill() if isinstance(job, QProcess) else job.abort()

    def poll(self):
        if self._on and self._job is None:
            self._timer.stop()
            self._job = self  # (till ask says what it is: it can answer at once)
            job = self.ask(self._answered)
            if self._job is self:
                self._job = job

    def _answered(self, data, why):
        if sip.isdeleted(self) or not self._on:
            return
        self._job = None
        if why is None and self._read(data):
            self._fails, self.why, self.asked = 0, "", time.time()
            self._say()
        else:
            self._fails += 1
            self.why = why or "it answered with something else"
        self._timer.start(round(self._wait() * 1000))
        self.show_face()
        self.noted.emit("" if self.known is not None else f"Can't show this: {self.why}")

    def _read(self, data) -> bool:
        try:
            return self.read(data) is not False
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):  # (it's whatever a server sent)
            return False

    def _wait(self) -> float:
        saver = self.browser.feature("power_saver")
        return self.every() * (SAVING if saver is not None and saver.saving else 1) * 2 ** min(self._fails, MOST_BACKOFF)

    def as_of(self, small) -> str:
        """The small line: when it's from instead, if it couldn't be asked since."""
        if not self._fails or not self.asked:
            return small
        return "As of " + time.strftime(portable("%-I:%M %p"), time.localtime(self.asked)) + " · can't check now"

    def main(self):
        return "ph.arrow-clockwise-bold", "Check Now", self.poll

    def fill_menu(self, menu, act):
        act(menu, "ph.arrow-square-out", "Open Page", self.open)
        act(menu, "ph.arrow-clockwise", "Check Now", self.poll)


def _words(value, most=200) -> str:
    return " ".join(value.split())[:most] if isinstance(value, str) else ""


# --- A service's status page -----------------------------------------------------------------------------------------

PART_STATES = {"operational": ("good", "Working"), "degraded_performance": ("busy", "Slow"),
               "partial_outage": ("bad", "Partly down"), "major_outage": ("bad", "Down"),
               "under_maintenance": ("busy", "Maintenance")}
INDICATORS = {"none": "good", "minor": "busy", "maintenance": "busy", "major": "bad", "critical": "bad"}


class StatusPage(Asking):
    TELLS = True
    OFFER, SAME, SURE = "Use the Lighter Version", True, False
    COMMAND = "Make a Moon of This Status Page"

    @staticmethod
    def clean(what):
        url = QUrl(what["url"]) if isinstance(what, dict) and isinstance(what.get("url"), str) else QUrl()
        if not url.host() or url.scheme() != "https" and url.host() not in ("127.0.0.1", "localhost"):
            return None
        port = f":{url.port()}" if url.port() != -1 else ""
        return {"url": f"{url.scheme()}://{url.host()}{port}", "name": _words(what.get("name"), 80),
                "part": _words(what.get("part"), 120)}

    @classmethod
    def offers(cls, url, text=""):
        host = QUrl(url).host().lower().removeprefix("www.")
        if not re.search(r"^status\.|(^|[.-]|[a-z])status\.(com|io|org|net|page)$|\.statuspage\.io$", host):
            return None
        what = cls.clean({"url": url})
        return what and {**what, "text": text}

    @classmethod
    def prepare(cls, browser, what, done):
        def got(data, why):
            try:
                name = _words(data["page"].get("name"), 80) if why is None and data["status"]["description"] else ""
                parts = cls.parts(data) if name else []
            except (AttributeError, KeyError, TypeError):
                name = ""
            if not name:
                done(None, "This page doesn't have a status Eclipse can read")
                return
            text = _words(what.get("text")).lower()  # (picked: "Git Operations ? Normal")
            part = max((n for n, _state in parts if text.startswith(n.lower())), key=len, default="")
            done({"url": what["url"], "name": name, "part": part}, part or name)
        ask_json(browser, what["url"] + "/api/v2/summary.json", got)

    def ask(self, done):
        return ask_json(self.browser, self.what["url"] + "/api/v2/summary.json", done)

    @staticmethod
    def parts(data) -> list[tuple[str, str]]:
        found = data.get("components")
        return [(_words(c["name"], 120), str(c.get("status"))) for c in (found if isinstance(found, list) else [])
                if isinstance(c, dict) and _words(c.get("name")) and c.get("group") is not True]

    def read(self, data):
        incidents = data.get("incidents")
        self.known = {"said": _words(data["status"]["description"], 80) or "Unknown",
                      "tone": INDICATORS.get(data["status"].get("indicator"), "busy"), "parts": self.parts(data),
                      "news": [_words(i["name"], 120) for i in (incidents if isinstance(incidents, list) else [])
                               if isinstance(i, dict) and _words(i.get("name"))]}

    def face(self):
        known, name = self.known, self.what["name"] or QUrl(self.what["url"]).host()
        if known is None:
            return {"icon": "ph.heartbeat", "title": name, "big": "…"}
        news = known["news"][0] if known["news"] else ""
        if self.what["part"]:
            state = next((s for n, s in known["parts"] if n == self.what["part"]), None)
            tone, said = PART_STATES.get(state, ("quiet", "Not listed any more" if state is None else "Unknown"))
            return {"icon": "ph.heartbeat", "title": f"{name} · {self.what['part']}", "big": said, "tone": tone,
                    "small": self.as_of(news if tone != "good" else "")}
        wrong = [(*PART_STATES.get(s, ("busy", "Unknown")), n) for n, s in known["parts"] if s != "operational"]
        wrong.sort(key=lambda w: w[0] != "bad")
        rows = [(tone, n, said) for tone, said, n in wrong[:3]]
        if len(wrong) > 3:
            rows.append(("quiet", f"{len(wrong) - 3} more", ""))
        said = "All Working" if known["tone"] == "good" and not wrong else known["said"]
        return {"icon": "ph.heartbeat", "title": name, "big": said, "tone": known["tone"], "small": self.as_of(news), "rows": rows}

    def outcome(self):
        known, part = self.known, self.what["part"]
        states = {n: PART_STATES.get(s, ("busy", "Unknown"))[1] for n, s in known["parts"]}
        if part:
            said = states.get(part, "Not listed any more")
            return said, f"{part}: {said}"
        wrong = [f"{n}: {said}" for n, said in states.items() if said != "Working"]
        said = "All Working" if known["tone"] == "good" and not wrong else known["said"]
        return "\n".join([said, *sorted(wrong), *sorted(known["news"])]), " · ".join([said, *(known["news"][:1] or wrong[:1])])

    def open(self):
        self.browser.open_url(self.what["url"])
        self.browser.bring_to_front()

    def fill_menu(self, menu, act):
        super().fill_menu(menu, act)
        parts = [n for n, _state in self.known["parts"]] if self.known else []
        if not parts:
            return
        which = self.browser._submenu(menu, "ph.list", "Show")
        for name in ["", *parts[:40]]:
            choice = which.addAction(name.replace("&", "&&") or "Everything", lambda n=name: self._show(n))
            choice.setCheckable(True)
            choice.setChecked(name == self.what["part"])

    def _show(self, part):
        self.what["part"] = part
        self.starts_over.emit()
        self.kept.emit()
        self.show_face()


# --- GitHub ----------------------------------------------------------------------------------------------------------

LATEST = """query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { defaultBranchRef {
  name target { ... on Commit { messageHeadline statusCheckRollup { contexts(first: 100) { nodes { __typename
  ... on CheckRun { name status conclusion detailsUrl checkSuite { workflowRun { workflow { name } } } }
  ... on StatusContext { context state targetUrl } } } } } } } } }"""
CHECK_TONES = {"pass": "good", "fail": "bad", "running": "busy"}


def latest_checks(nodes) -> list[dict]:
    """The rollup's checks, as `gh pr view` gives them, one of each name (run again, the last of them)."""
    kept = {}
    for node in nodes:
        run = ((node.get("checkSuite") or {}).get("workflowRun") or {}).get("workflow") or {}
        node = {**node, "workflowName": node.get("workflowName") or run.get("name")}
        number = [int(n) for n in re.findall(r"\d+", node.get("detailsUrl") or "")]
        key = (node["workflowName"], node.get("name") or node.get("context"))
        if key not in kept or number >= kept[key][0]:
            kept[key] = (number, node)
    return [node for _number, node in kept.values()]


class GitHubChecks(Asking):
    TELLS = True
    EVERY, RUNNING = 120, 30  # (while some are running)
    OFFER = "Just Its Checks"
    COMMAND = "Make a Moon of These GitHub Checks"

    @staticmethod
    def clean(what):
        repo, pull = (what.get("repo"), what.get("pull")) if isinstance(what, dict) else (None, None)
        if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]{1,100}/[\w.-]{1,100}", repo) or repo.startswith("-"):
            return None
        return {"repo": repo, "pull": pull if isinstance(pull, int) and not isinstance(pull, bool) and pull > 0 else 0}

    @classmethod
    def offers(cls, url, text=""):
        pull, repo = github_pull(url), github_repo(url)
        if pull is None and repo is None or find_tool("gh") is None:
            return None
        return cls.clean({"repo": "/".join(pull[:2] if pull else repo), "pull": pull[2] if pull else 0})

    @classmethod
    def prepare(cls, browser, what, done):
        done(what, f"{what['repo']} #{what['pull']}" if what["pull"] else what["repo"])

    def ask(self, done):
        repo, pull = self.what["repo"], self.what["pull"]
        if pull:
            return ask_gh(self, ["pr", "view", str(pull), "--repo", repo, "--json", FIELDS + ",title"], done)
        owner, name = repo.split("/")
        return ask_gh(self, ["api", "graphql", "-f", f"query={LATEST}", "-f", f"owner={owner}", "-f", f"name={name}"], done)

    def read(self, data):
        if self.what["pull"]:
            title, state, nodes = data["title"], data["state"], data.get("statusCheckRollup") or []
            review = {"APPROVED": "Approved", "CHANGES_REQUESTED": "Changes requested",
                      "REVIEW_REQUIRED": "Review required"}.get(data.get("reviewDecision") or "", "")
            if data.get("mergeable") == "CONFLICTING":
                review = "Has conflicts"
        else:
            branch = data["data"]["repository"]["defaultBranchRef"]
            commit = branch["target"]
            title, state, review = commit["messageHeadline"], "OPEN", branch["name"]
            nodes = ((commit.get("statusCheckRollup") or {}).get("contexts") or {}).get("nodes") or []
        found = latest_checks(nodes)
        names = [node.get("name") or node.get("context") for node in found]
        found = [{**node, "workflowName": node["workflowName"] if names.count(name) > 1 else None}
                 for node, name in zip(found, names)]  # (which workflow it's in, only where that tells two apart)
        self.known = {"title": _words(title), "state": state, "review": review,
                      "checks": [(CHECK_TONES[s], _words(n, 120)) for n, s, _link in checks({"statusCheckRollup": found})]}

    def outcome(self):
        """How it came out. While it's running isn't news (but then, passing again is)."""
        known, pull = self.known, self.what["pull"]
        if known["state"] in ("MERGED", "CLOSED"):
            return known["state"], known["state"].title()
        review = known["review"] if pull else ""
        bad = sorted(name for tone, name in known["checks"] if tone == "bad")
        if bad:
            failed = f"{bad[0]} failed" if len(bad) == 1 else f"{len(bad)} checks failed"
            return "\n".join([review, *bad]), " · ".join(filter(None, (failed, review)))
        if any(tone == "busy" for tone, _name in known["checks"]):
            return f"{review}\nrunning", None
        passed = "Checks passed" if known["checks"] else "No checks"
        return f"{review}\n{passed}", " · ".join(filter(None, (passed, review)))

    def every(self):
        busy = self.known and any(tone == "busy" for tone, _name in self.known["checks"])
        return self.RUNNING if busy else self.EVERY

    def face(self):
        repo, pull = self.what["repo"], self.what["pull"]
        face = {"icon": "ph.github-logo", "title": f"{repo.split('/')[1]} #{pull}" if pull else repo.split("/")[1]}
        known = self.known
        if known is None:
            return {**face, "big": "…"}
        small = self.as_of(" · ".join(part for part in (known["review"], known["title"]) if part))
        if known["state"] in ("MERGED", "CLOSED"):
            return {**face, "big": known["state"].title(), "tone": "good" if known["state"] == "MERGED" else "quiet",
                    "small": small}
        count = lambda tone: sum(1 for t, _name in known["checks"] if t == tone)
        if count("bad"):
            big, tone = f"{count('bad')} Failing", "bad"
        elif count("busy"):
            big, tone = f"{count('busy')} Running", "busy"
        elif known["checks"]:
            big, tone = "Checks Passed", "good"
        else:
            big, tone = "No Checks", "quiet"
        rows = [(t, name, "") for t, name in known["checks"] if t in ("bad", "busy")]
        if len(rows) > 4:
            rows = rows[:3] + [("quiet", f"{len(rows) - 3} more", "")]
        return {**face, "big": big, "tone": tone, "small": small, "rows": rows}

    def open(self):
        repo, pull = self.what["repo"], self.what["pull"]
        self.browser.open_url(f"https://github.com/{repo}/" + (f"pull/{pull}/checks" if pull else "actions"))
        self.browser.bring_to_front()


# --- Weather ---------------------------------------------------------------------------------------------------------

PLACES = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
SKIES = [((0,), "Clear", "sun"), ((1, 2), "Partly Cloudy", "cloud-sun"), ((3,), "Cloudy", "cloud"),
         ((45, 48), "Fog", "cloud-fog"), ((51, 53, 55, 56, 57), "Drizzle", "cloud-rain"),
         ((61, 63, 65, 66, 67, 80, 81, 82), "Rain", "cloud-rain"), ((71, 73, 75, 77, 85, 86), "Snow", "cloud-snow"),
         ((95, 96, 99), "Thunderstorms", "cloud-lightning")]
NIGHT = {"sun": "ph.moon", "cloud-sun": "ph.cloud-moon"}
DAY = {"sun": "ph.sun", "cloud-sun": "ph.cloud-sun", "cloud": "ph.cloud", "cloud-fog": "ph.cloud-fog",
       "cloud-rain": "ph.cloud-rain", "cloud-snow": "ph.cloud-snow", "cloud-lightning": "ph.cloud-lightning"}


def with_query(url, **values) -> str:
    query = QUrlQuery()
    for key, value in values.items():
        query.addQueryItem(key, bytes(QUrl.toPercentEncoding(str(value))).decode())
    address = QUrl(url)
    address.setQuery(query)
    return address.toString(QUrl.ComponentFormattingOption.FullyEncoded)


def usual_unit() -> str:
    return "F" if QLocale.system().measurementSystem() == QLocale.MeasurementSystem.ImperialUSSystem else "C"


class Weather(Asking):
    TELLS = True
    EVERY = 15 * 60

    @staticmethod
    def clean(what):
        if not isinstance(what, dict) or not _words(what.get("place")):
            return None
        spot = [what.get("lat"), what.get("lon")]
        if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and abs(n) <= most
                   for n, most in zip(spot, (90, 180))):
            return None
        return {"place": _words(what["place"], 80), "lat": round(spot[0], 2), "lon": round(spot[1], 2),
                "unit": what["unit"] if what.get("unit") in ("F", "C") else usual_unit()}

    @classmethod
    def prepare(cls, browser, what, done):
        """`what`: only {"place": what was typed}, so far."""
        typed = _words(what.get("place"), 80)
        name, _comma, region = (part.strip() for part in typed.partition(","))

        def got(data, why):
            found = data.get("results") if isinstance(data, dict) else None
            found = [r for r in found if isinstance(r, dict)] if isinstance(found, list) else []
            if region:  # ("Portland, Maine", "Paris, US")
                found = [r for r in found if region.lower() in
                         [_words(r.get(key)).lower() for key in ("admin1", "country", "country_code")]] or found
            made = cls.clean({"place": found[0].get("name"), "lat": found[0].get("latitude"),
                              "lon": found[0].get("longitude")}) if found else None
            if made is None:
                done(None, f"Couldn't look up {typed}: {why}" if why else f"Couldn't find a place called {typed}")
            else:
                done(made, made["place"])
        ask_json(browser, with_query(PLACES, name=name, count=10), got)

    def ask(self, done):
        return ask_json(self.browser, with_query(
            FORECAST, latitude=self.what["lat"], longitude=self.what["lon"], current="temperature_2m,weather_code,is_day",
            daily="temperature_2m_max,temperature_2m_min", forecast_days=1, timezone="auto",
            temperature_unit="fahrenheit" if self.what["unit"] == "F" else "celsius"), done)

    def read(self, data):
        now, day = data["current"], data["daily"]
        self.known = {"now": round(now["temperature_2m"]), "sky": now["weather_code"], "day": now.get("is_day") != 0,
                      "high": round(day["temperature_2m_max"][0]), "low": round(day["temperature_2m_min"][0])}

    def face(self):
        known = self.known
        if known is None:
            return {"icon": "ph.cloud-sun", "title": self.what["place"], "big": "…"}
        said, look = next(((said, look) for codes, said, look in SKIES if known["sky"] in codes), ("", "cloud"))
        icon = DAY[look] if known["day"] else NIGHT.get(look, DAY[look])
        return {"icon": icon, "title": self.what["place"], "big": f"{known['now']}°" + (f" {said}" if said else ""),
                "small": self.as_of(f"High {known['high']}° · Low {known['low']}°")}

    def outcome(self):
        said = next((said for codes, said, _look in SKIES if self.known["sky"] in codes), "")
        return (said, f"{said}, {self.known['now']}°") if said else None

    def open(self):
        from .command_bar import search_url
        engine = self.browser.store.settings.get("search_engine", "google")
        self.browser.open_url(search_url(f"weather {self.what['place']}", engine))
        self.browser.bring_to_front()

    def fill_menu(self, menu, act):
        act(menu, "ph.arrow-clockwise", "Check Now", self.poll)
        other = "C" if self.what["unit"] == "F" else "F"
        act(menu, "ph.thermometer", f"Show °{other}", lambda: self._unit(other))
        act(menu, "ph.info", "Weather Data by Open-Meteo",
            lambda: self.browser.open_url("https://open-meteo.com/"))

    def _unit(self, unit):
        self.what["unit"] = unit
        self.kept.emit()
        if self._on:
            self.stop()  # (one being asked is in the other unit)
            self.known = None
            self.start()


# --- Timer and clock -------------------------------------------------------------------------------------------------

LONGEST = 100 * 3600


def timer_seconds(text: str) -> int | None:
    """"10", "10 min", "1h 30m", "90s", "1:30" (minutes and seconds), "1:30:00" → seconds."""
    text = text.strip().lower()
    if re.fullmatch(r"\d{1,3}(:[0-5]?\d){1,2}", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
    else:
        if re.fullmatch(r"\d+(\.\d+)?", text):
            text += "m"
        pieces = re.findall(r"(\d+(?:\.\d+)?)\s*(h(?:ou)?rs?|h|m(?:in(?:ute)?s?)?|s(?:ec(?:ond)?s?)?)(?![a-z])", text)
        if not pieces or re.sub(r"(\d+(?:\.\d+)?)\s*(h(?:ou)?rs?|h|m(?:in(?:ute)?s?)?|s(?:ec(?:ond)?s?)?)(?![a-z])|and|[\s,]",
                                "", text):
            return None
        total = round(sum(float(n) * {"h": 3600, "m": 60, "s": 1}[unit[0]] for n, unit in pieces))
    return total if 1 <= total <= LONGEST else None


def clock_text(seconds) -> str:
    seconds = max(math.ceil(seconds), 0)
    hours, minutes = seconds // 3600, seconds // 60 % 60
    return f"{hours}:{minutes:02d}:{seconds % 60:02d}" if hours else f"{minutes}:{seconds % 60:02d}"


def length_text(seconds) -> str:
    parts = [(seconds // 3600, "hr"), (seconds // 60 % 60, "min"), (seconds % 60, "sec")]
    return " ".join(f"{n} {unit}" for n, unit in parts if n)


def ring(browser, what, more=None):
    """`more`: what gives it another five minutes, from the notice."""
    QApplication.beep()
    if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive:
        QApplication.alert(browser, BOUNCE_MS)  # (what it says is in Eclipse's window)
    name = what.get("name")
    browser.toast(f"{name}: time's up" if name else f"Your {length_text(what['seconds'])} timer is up",
                  *((more, "5 More Minutes") if more is not None else ()))


class Timer(Native):
    """what: how long it is, and when it's up (until), or what's left of it (left) while it's paused."""

    @staticmethod
    def clean(what):
        number = lambda n: isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)
        if not isinstance(what, dict) or not number(what.get("seconds")) or not 1 <= what["seconds"] <= LONGEST:
            return None
        seconds, until, left = round(what["seconds"]), what.get("until"), what.get("left")
        if not number(until) or until > time.time() + LONGEST:
            until = None
        left = min(max(float(left), 0.0), LONGEST) if number(left) else float(seconds)
        return {"seconds": seconds, "until": until, "left": left if until is None else 0.0}

    def __init__(self, browser, what, parent):
        super().__init__(browser, what, parent)
        self._timer = QTimer(self, singleShot=True, timeout=self._tick)
        self._rung = self.left() <= 0  # (up while Eclipse was closed: nothing's said about it now)

    @staticmethod
    def title(what):
        return f"{length_text(what['seconds'])} timer"

    def left(self) -> float:
        return self.what["left"] if self.what["until"] is None else self.what["until"] - time.time()

    def face(self):
        left, whole = self.left(), self.what["seconds"]
        face = {"icon": "ph.timer", "title": f"{length_text(whole)} timer", "done": 1 - left / whole}
        if left <= 0:
            return {**face, "big": "Time's Up", "tone": "busy", "done": 1,
                    "small": "" if self.on_card else "Double-click to start it again"}
        if self.what["until"] is None:
            return {**face, "big": clock_text(left), "tone": "quiet", "small": "Paused" if self.on_card else "Paused · double-click to go on"}
        ends = time.strftime(portable("%-I:%M %p"), time.localtime(self.what["until"]))
        return {**face, "big": clock_text(left), "small": f"Ends at {ends}"}

    def start(self):
        self._tick()

    def stop(self):
        self._timer.stop()

    def _tick(self):
        self.show_face()
        if self.what["until"] is None:
            return
        left = self.left()
        if left > 0:
            self._timer.start(max(math.ceil((left % 1 or 1) * 1000), 20))  # (as the second changes)
        elif not self._rung:
            self._rung = True
            self._call(True)
            self.ring()

    def _call(self, on):
        if on != self.calling:
            self.calling = on
            self.calls.emit()

    def ring(self):
        ring(self.browser, {**self.what, "name": self.name}, lambda: sip.isdeleted(self) or self._more())

    def _run(self, left, going=True):
        self.what.update(until=time.time() + left if going else None, left=0.0 if going else left)
        self._rung = False
        self._call(False)
        self._timer.stop()
        self.kept.emit()
        self._tick()

    def open(self):
        """Double-clicked: pause, go on, or start again."""
        left = self.left()
        if left <= 0:
            self._run(self.what["seconds"])
        else:
            self._run(left, going=self.what["until"] is None)

    def main(self):
        if self.left() <= 0:
            return "ph.arrow-counter-clockwise-bold", "Start Again", self.open
        return ("ph.play-fill", "Go On", self.open) if self.what["until"] is None else ("ph.pause-fill", "Pause", self.open)

    def fill_menu(self, menu, act):
        left = self.left()
        if left > 0:
            paused = self.what["until"] is None
            act(menu, "ph.play" if paused else "ph.pause", "Go On" if paused else "Pause", self.open)
        act(menu, "ph.arrow-counter-clockwise", "Start Over", lambda: self._run(self.what["seconds"]))
        act(menu, "ph.plus", "Add 5 Minutes", self._more)
        act(menu, "ph.timer", "Change How Long…", self._ask)

    def _ask(self):
        self.browser.bring_to_front()
        ask_text(self.browser, "How Long", "10 min, 1h 30m or 1:30", self.set_length, text=length_text(self.what["seconds"]), action="Set")

    def set_length(self, typed):
        """From the start, that long: running, unless it was paused."""
        seconds = timer_seconds(typed)
        if seconds is None:
            self.browser.toast("Type how long as 10 min, 1h 30m or 1:30")
            return
        paused = self.left() > 0 and self.what["until"] is None
        self.what["seconds"] = seconds
        self._run(seconds, going=not paused)

    def _more(self):
        left = max(self.left(), 0) + 300
        paused = self.what["until"] is None
        self.what["seconds"] = min(max(self.what["seconds"], math.ceil(left)), LONGEST)
        self._run(min(left, LONGEST), going=not paused)


class Clock(Native):
    @staticmethod
    def clean(what):
        zone = what.get("zone") if isinstance(what, dict) else None
        try:
            ZoneInfo(zone)
        except (KeyError, OSError, TypeError, ValueError):
            return None
        return {"zone": zone, "place": _words(what.get("place"), 80) or zone.rsplit("/", 1)[-1].replace("_", " ")}

    @staticmethod
    def title(what):
        return _words(what.get("place"), 80)

    def __init__(self, browser, what, parent):
        super().__init__(browser, what, parent)
        self._timer = QTimer(self, singleShot=True, timeout=self.start)

    def face(self, now=None):
        now = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(ZoneInfo(self.what["zone"]))
        minutes = round((now.utcoffset() - now.astimezone().utcoffset()).total_seconds() / 60)
        hours, rest = divmod(abs(minutes), 60)
        by = length_text(abs(minutes) * 60) if rest else f"{hours} hour{'s' if hours != 1 else ''}"  # ("5 hr 45 min")
        apart = f"{by} {'ahead' if minutes > 0 else 'behind'}" if minutes else "same time as here"
        return {"icon": "ph.clock", "title": self.what["place"], "big": now.strftime(portable("%-I:%M %p")),
                "small": f"{now.strftime('%A')} · {apart}"}

    def start(self):
        self.show_face()
        self._timer.start(round((60 - time.time() % 60) * 1000) + 30)  # (as the minute changes)

    def stop(self):
        self._timer.stop()


# --- The next eclipse ------------------------------------------------------------------------------------------------

class Eclipse(Native):
    """what: {"total": only the total ones, "told": the last one, and what of it, you were told of}"""

    TELLS = EVERY_TIME = True
    TELL = ("Tell Me the Day Before, and as It Happens", "an eclipse is a day away, and as it happens")

    @staticmethod
    def clean(what):
        if not isinstance(what, dict):
            return None
        return {"total": what.get("total") is True, "told": what["told"][:40] if isinstance(what.get("told"), str) else ""}

    @staticmethod
    def title(what):
        return "The next eclipse"

    def __init__(self, browser, what, parent):
        self.telling = False
        super().__init__(browser, what, parent)
        self._timer = QTimer(self, singleShot=True, timeout=self.start)

    def look(self, now=None):
        """(the one it's about, how it stands: "ahead", "tomorrow", "due" or "now", its face)"""
        now = now or datetime.datetime.now(datetime.timezone.utc)
        last, one = eclipse_days.next_eclipse(now, self.what["total"])
        if one is None:
            return None, "ahead", {"icon": "ph.sun", "title": "Solar Eclipse", "big": "After 2050"}
        here = one.at.astimezone()
        days, left = (here.date() - now.astimezone().date()).days, one.at - now
        if left <= eclipse_days.UNDER_WAY:
            how, big = "now", "Now"
        elif days <= 0:
            minutes = math.ceil(left.total_seconds() / 60)
            how, big = "due", f"{minutes // 60} hr {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
        else:
            how, big = ("tomorrow", "Tomorrow") if days == 1 else ("ahead", f"{days:,} Days")
        gone = 1.0 if how == "now" else 0.0 if last is None else min((now - last) / (one.at - last), 0.99)
        return one, how, {
            "icon": "ph.sun", "title": f"{one.kind.title()} Eclipse", "big": big, "tone": "busy" if how != "ahead" else "plain",
            "small": here.strftime(portable("%b %-d, %Y at %-I:%M %p")), "where": one.where[0].upper() + one.where[1:],
            "sky": (one.kind, round(gone, 2))}

    def face(self):
        return self.look()[2]

    def start(self):
        self.show_face()
        self._say()
        self._timer.start(round((60 - time.time() % 60) * 1000) + 30)  # (as the minute changes)

    def stop(self):
        self._timer.stop()

    # (each is told once: also if Eclipse is opened in the middle of it, and not again if it's opened twice)

    def tell(self, on):
        self.telling = on
        self._say()

    def _say(self, now=None):
        now = now or datetime.datetime.now(datetime.timezone.utc)
        one, how, _face = self.look(now)
        # (a day before to the hour, and not as the date changes, at midnight)
        if not self.telling or one is None or how != "now" and one.at - now > datetime.timedelta(days=1):
            return
        day, how = ("tomorrow" if how == "tomorrow" else "today"), "now" if how == "now" else "soon"
        told = f"{one.at:%Y%m%d} {how}"
        if told == self.what["told"]:
            return
        self.what["told"] = told
        self.kept.emit()
        self.says.emit("ahead", None)
        when = one.at.astimezone().strftime(portable("%-I:%M %p"))
        self.says.emit(how, f"{one.kind.title()} solar eclipse " + (
            f"{day} at {when}, {one.where}" if how == "soon" else f"now, {one.where}"))

    def open(self):
        one = self.look()[0]
        if one is not None:
            self.browser.open_url(one.page)
            self.browser.bring_to_front()

    def fill_menu(self, menu, act):
        act(menu, "ph.book-open", "Read About It", self.open)
        only = menu.addAction("Only Total Eclipses")
        only.setCheckable(True)
        only.setChecked(self.what["total"])
        only.triggered.connect(self._only)
        act(menu, "ph.info", eclipse_days.CREDIT, lambda: self.browser.open_url("https://eclipse.gsfc.nasa.gov/solar.html"))

    def _only(self, on):
        self.what["total"] = on
        self.kept.emit()
        self.show_face()
        self._say()


# --- The days till something -----------------------------------------------------------------------------------------

class Countdown(Native):
    """what: {"day": as 2027-01-15, "of": what's then, "paper": the Constellation it's when it's due, if it is (then the day
    is as that says), "told": the last you were told of it}"""

    TELLS = EVERY_TIME = True
    TELL = ("Tell Me the Day Before, and on the Day", "it's a day away, and on the day")

    @staticmethod
    def clean(what):
        if not isinstance(what, dict) or not isinstance(what.get("day"), str) or days.date_of(what["day"]) is None:
            return None
        return {"day": what["day"], "of": _words(what.get("of"), 80), "paper": _words(what.get("paper"), 40), "told": _words(what.get("told"), 40)}

    @staticmethod
    def title(what):
        return what["of"] or "Countdown"

    def __init__(self, browser, what, parent):
        self.telling = False
        super().__init__(browser, what, parent)
        self._timer = QTimer(self, singleShot=True, timeout=self.start)

    def _paper(self):
        feature = self.browser.feature("constellations") if self.what["paper"] else None
        return feature.store.get(self.what["paper"]) if feature is not None else None

    def day(self) -> datetime.date:
        paper = self._paper()
        now = {"day": paper["assignment"]["due"] or self.what["day"], "of": _words(paper["name"], 80)} if paper is not None else {}
        if any(self.what[k] != v for k, v in now.items()):  # (kept here as well: the paper may be deleted, or on another computer)
            self.what.update(now)
            self.kept.emit()
        return days.date_of(self.what["day"])

    def face(self, today=None):
        today, day = today or datetime.date.today(), self.day()
        left = (day - today).days
        big = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(left) or (f"{left:,} Days" if left > 0 else f"{-left:,} Days Ago")
        return {"icon": "ph.calendar-check", "title": self.title(self.what), "big": big,
                "tone": "quiet" if left < 0 else "busy" if left < 2 else "plain",
                "small": f"{'Due ' if self.what['paper'] else ''}{days.DAYS[day.weekday()]}, {days.day_words(day.isoformat(), today)}"}

    def start(self):
        self.show_face()
        self._say()
        self._timer.start(round((60 - time.time() % 60) * 1000) + 30)  # (as the minute changes: the day may have, asleep)

    def stop(self):
        self._timer.stop()

    def tell(self, on):
        self.telling = on
        self._say()

    def _say(self, today=None):
        day = self.day()
        left = (day - (today or datetime.date.today())).days
        told = f"{day.isoformat()} {left}"
        if not self.telling or left not in (0, 1) or told == self.what["told"]:
            return
        self.what["told"] = told
        self.kept.emit()
        self.says.emit("ahead", None)
        self.says.emit("soon", f"{self.name or self.title(self.what)}: {'today' if not left else 'tomorrow'}")

    def open(self):
        """Double-clicked: its Constellation, or another day."""
        paper = self._paper()
        if paper is not None:
            self.browser.feature("constellations").open(paper)
            self.browser.bring_to_front()
        else:
            self._ask()

    def _ask(self):
        self.browser.bring_to_front()
        ask_text(self.browser, "Count Down To", "Jan 15, 1/15 or 2027-01-15", self.set_day, text=days.day_words(self.what["day"]), action="Save")

    def set_day(self, typed):
        day = days.day_in(typed)
        if not day:
            self.browser.toast("Type the day as Jan 15, 1/15 or 2027-01-15")
            return
        self.what["day"] = day
        self.kept.emit()
        self.show_face()
        self._say()

    def fill_menu(self, menu, act):
        if self._paper() is not None:
            act(menu, "ph.arrow-square-out", "Open Its Constellation", self.open)
        else:
            act(menu, "ph.calendar-blank", "Change the Day…", self._ask)


NATIVE = {"status": StatusPage, "github": GitHubChecks, "weather": Weather, "timer": Timer, "clock": Clock,
          "eclipse": Eclipse, "countdown": Countdown}


def typed_moon(text: str) -> tuple[str, dict, str, str] | None:
    """What's typed in ⌘T that asks for one of these: (its kind, its `what`, a title, an icon)."""
    if note := re.fullmatch(r"\s*note(?::\s*|\s+)(\S.{0,999}?)\s*", text, re.IGNORECASE):  # ("release notes" isn't one)
        return "note", {"text": note[1]}, f"Note: {note[1]}", "ph.note-pencil"
    if counts := re.fullmatch(r"\s*(?:countdown|days\s+(?:to|until|till))\s+(.{1,120}?)\s*", text, re.IGNORECASE):
        day, name = days.day_and_name(counts[1])
        return ("countdown", {"day": day, "of": name}, f"Countdown to {name or days.day_words(day)}", "ph.calendar-check") if day else None
    m = re.fullmatch(r"\s*(?:(timer|weather|clock)\s+(?:for\s+|in\s+)?(.{1,80}?)|(.{1,80}?)\s+(timer|weather|clock)"
                     r"|time\s+in\s+(.{1,80}?))\s*", text, re.IGNORECASE)
    if not m:
        return None
    word, rest = ("clock", m[5]) if m[5] else ((m[1] or m[4]).lower(), m[2] or m[3])
    if word == "timer":
        seconds = timer_seconds(rest)
        return None if seconds is None else ("timer", {"seconds": seconds, "left": seconds},
                                             f"{length_text(seconds)} timer", "ph.timer")
    place = rest.strip().title() if rest.islower() else rest.strip()
    if word == "weather":
        return "weather", {"place": place}, f"Weather in {place}", "ph.cloud-sun"
    zone = find_zone(rest)
    return None if zone is None else ("clock", {"zone": zone, "place": place}, f"Clock for {place}", "ph.clock")

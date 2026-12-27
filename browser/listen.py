# Listen to This Page: Reader's article read aloud in one of your computer's own voices, the sentence it's on
# highlighted and kept in view (⌥⇧⌘L, Listen in Reader's bar, or ⌘T). It goes on while you use other tabs: a card at
# the bottom of the sidebar pauses it, skips on a paragraph or stops it, and has its speed and voice (right-click).
#
# The sentences are read out of Reader's own page once (in the application world: the page's JavaScript is off) and
# kept here, so it needs Reader no more after that; each Reader showing the same article marks where it is (the CSS
# Custom Highlight API: nothing in the page is changed). Spoken by Qt's text-to-speech, on this computer: nothing is
# sent anywhere. The engine's only made the first time it's used.

import json
import re

from PyQt6 import sip
from PyQt6.QtCore import QLocale, QObject, QTimer
from PyQt6.QtTextToSpeech import QTextToSpeech

from .features import Feature
from .now_playing import NowPlayingCard
from .reader import WORLD

ENGINE = None  # (the system's own; the tests' is Qt's silent "mock")
RATE_SETTING, VOICE_SETTING = "listen_rate", "listen_voices"
RATES = [("Slower", -0.3), ("Normal", 0.0), ("Faster", 0.25), ("Fastest", 0.5)]
WORDS_A_MINUTE = 175
HAN = re.compile("[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
SETTLE_MS = 150  # (what the engine gets to stop in, before it's asked for the next)
KEYS = "Ctrl+Alt+Shift+L"

# Reader's article as sentences: [{"text", "block"}], with each one's place kept for MARK. A block (a paragraph, a
# heading, a list item) is the text not already in a block inside it; code and tables aren't read out.
COLLECT = r"""
(() => {
  const root = document.querySelector('main');
  if (!root) return null;
  const BLOCK = 'p, h1, h2, h3, h4, h5, h6, li, blockquote, figcaption, dt, dd, div';
  const blocks = new Map();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const parent = node.parentElement;
    if (!node.data.trim() || parent.closest('pre, table, .meta, .site, sup')) continue;
    const block = parent.closest(BLOCK) || root;
    if (!blocks.has(block)) blocks.set(block, []);
    blocks.get(block).push(node);
  }
  const lang = document.documentElement.lang || undefined;
  let segmenter;
  try { segmenter = new Intl.Segmenter(LANG || lang, {granularity: 'sentence'}); }
  catch (e) { segmenter = new Intl.Segmenter(undefined, {granularity: 'sentence'}); }
  const ranges = [], found = [];
  let number = 0;
  for (const nodes of blocks.values()) {
    const text = nodes.map((n) => n.data).join('');
    const place = (at, end) => {
      for (const node of nodes) {
        if (end ? at <= node.data.length : at < node.data.length) return [node, at];
        at -= node.data.length;
      }
      const last = nodes[nodes.length - 1];
      return [last, last.data.length];
    };
    for (const {segment, index} of segmenter.segment(text)) {
      const said = segment.replace(/\s+/g, ' ').trim();
      if (!/[\p{L}\p{N}]/u.test(said)) continue;
      const start = index + segment.length - segment.trimStart().length;
      const range = document.createRange();
      range.setStart(...place(start, false));
      range.setEnd(...place(index + segment.trimEnd().length, true));
      ranges.push(range);
      found.push({text: said, block: number});
    }
    number++;
  }
  window.eclipseListen = ranges;
  return found;
})()
"""
MARK = r"""
(() => {
  const range = (window.eclipseListen || [])[INDEX];
  CSS.highlights.delete('eclipse-listen');
  if (!range) return false;
  CSS.highlights.set('eclipse-listen', new Highlight(range));
  const box = range.getBoundingClientRect();
  if (FOLLOW && (box.top < 60 || box.bottom > innerHeight - 80))
    scrollTo({top: scrollY + box.top - innerHeight / 3, behavior: 'smooth'});
  return true;
})()
"""


def next_block(sentences: list[dict], at: int) -> int | None:
    """Where the next paragraph starts, or None at the last."""
    return next((i for i in range(at + 1, len(sentences)) if sentences[i]["block"] != sentences[at]["block"]), None)


def word_count(text: str) -> float:
    """Its words; Chinese and Japanese, with no spaces between them, by the character (two to a word, as in Reader)."""
    return len(HAN.sub(" ", text).split()) + len(HAN.findall(text)) / 2


def minutes_left(sentences: list[dict], at: int) -> str:
    words = sum(word_count(s["text"]) for s in sentences[at:])
    minutes = round(words / WORDS_A_MINUTE)
    return f"{minutes} min left" if minutes else "Under a minute left"


def article_language(article: dict | None) -> str:
    """The article's language as its page gives it ("en-US", "es"), or "" if that isn't one."""
    lang = str((article or {}).get("lang") or "").strip().replace("_", "-")
    return lang if lang and QLocale(lang).language() != QLocale.Language.C else ""


class Listener(QObject):
    """What's being read: its sentences, where it is, and the voice. The card's controller, too."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.card = None
        self.speech = None
        self.sentences: list[dict] = []
        self.at = 0
        self.paused = False
        self.url = self.title = self.lang = ""  # (the article's page)
        self.tab_id = ""  # (the tab it was started in)
        self.source = None  # (and the Reader)
        self.readers: list = []  # (every Reader there is: each showing this article marks the sentence)
        self._saying = False  # (between asking for a sentence and it being done)
        # The Mac's engine says it has stopped (or even started) a moment after it's told to, after whatever was asked
        # of it meanwhile: taken for the next sentence's end, skipping ahead lost one. So after a stop, the next waits
        # for it to settle (quick skips become one), and a sentence is done only once it has been heard to start
        self._heard = False
        self._settle = QTimer(self, singleShot=True, interval=SETTLE_MS, timeout=self._settled)

    # --- The voice -----------------------------------------------------------------------------------------

    def _engine(self) -> QTextToSpeech:
        if self.speech is None:
            self.speech = QTextToSpeech(ENGINE, self) if ENGINE else QTextToSpeech(self)
            self.speech.stateChanged.connect(self._state)
        return self.speech

    def _language(self) -> str:
        return (self.lang or QLocale.system().bcp47Name()).split("-")[0].lower()

    def voices(self) -> list:
        """The voices for the article's language (its locale set on the engine: that's whose voices it lists)."""
        speech = self._engine()
        language = QLocale(self.lang).language() if self.lang else QLocale.system().language()
        there = [l for l in speech.availableLocales() if l.language() == language]
        wanted = [l for l in there if l == QLocale(self.lang)] or \
                 [l for l in there if l == QLocale.system()] or there
        if wanted and speech.locale() != wanted[0]:
            speech.setLocale(wanted[0])
        return speech.availableVoices() if wanted else []

    def _set_voice(self):
        settings = self.window.store.settings
        speech, voices = self._engine(), self.voices()
        chosen = (settings.get(VOICE_SETTING) or {}).get(self._language())
        voice = next((v for v in voices if v.name() == chosen), None)
        if voice is not None:
            speech.setVoice(voice)
        speech.setRate(float(settings.get(RATE_SETTING, 0.0)))

    def choose_voice(self, name):
        self.window.store.settings.setdefault(VOICE_SETTING, {})[self._language()] = name
        self._changed_voice()

    def choose_rate(self, rate):
        self.window.store.settings[RATE_SETTING] = rate
        self._changed_voice()

    def _changed_voice(self):
        self.window.store.schedule_save()
        self._hush()
        self._set_voice()
        if self.sentences and not self.paused:
            self._say_soon()  # (the sentence it's on again, as it'll sound now)

    # --- Reading -------------------------------------------------------------------------------------------

    @property
    def active(self) -> bool:
        return bool(self.sentences)

    def start(self, reader, sentences):
        self._hush()
        self.sentences, self.at, self.paused = sentences, 0, False
        self.url, self.title = reader.page_url.toString(), (reader.article or {}).get("title") or ""
        self.lang = article_language(reader.article)
        tab = reader.tab or self.window.current_tab  # (a Little window's Reader has its own page, not the tab behind)
        self.tab_id = tab.id if tab is not None else ""
        self.source = reader
        self._set_voice()
        if self._engine().state() == QTextToSpeech.State.Error:
            self.stop()
            self.window.toast("There's no voice to read with on this computer")
            return
        self._say_soon()

    def _say(self):
        self._saying, self._heard = True, False
        self._engine().say(self.sentences[self.at]["text"])
        self.show()

    def _say_soon(self):
        """The sentence it's at, once the engine has stopped the one before."""
        self._settle.start()
        self.show()

    def _settled(self):
        if self.sentences and not self.paused and not self._saying:
            if self._engine().state() == QTextToSpeech.State.Ready:
                self._say()
            else:
                self._settle.start()

    def _hush(self):
        self._saying = False  # (it's ready when stopped, too: not on to the next sentence)
        self._settle.stop()
        if self.speech is not None:
            self.speech.stop()

    def _state(self, state):
        if state == QTextToSpeech.State.Speaking:
            self._heard = True
        elif state == QTextToSpeech.State.Ready and self._saying and self._heard and not self.paused:
            self._saying = False
            QTimer.singleShot(0, self._next)  # (not from inside the engine's own signal)
        elif state == QTextToSpeech.State.Error and self._saying:
            self.stop()
            self.window.toast("That voice stopped working: try another")

    def _next(self):
        if not self.sentences or self._saying or self._settle.isActive() or self.paused:
            return
        if self.at + 1 >= len(self.sentences):
            self.stop()
            return
        self.at += 1
        self._say()

    def toggle(self):
        if not self.sentences:
            return
        self.paused = not self.paused
        if self.paused:
            self._hush()
        else:
            self._say_soon()  # (from the start of the sentence it was on)
        self.show()

    def next_track(self):
        """On to the next paragraph."""
        there = next_block(self.sentences, self.at) if self.sentences else None
        if there is None:
            self.stop()
            return
        self._hush()
        self.at = there
        if self.paused:
            self.show()
        else:
            self._say_soon()

    def stop(self):
        self._hush()
        self.sentences, self.at, self.paused = [], 0, False
        self.show()
        self.url = ""

    # --- What shows it: the card, and Readers with this article ---------------------------------------------------

    def reading(self, reader) -> bool:
        return self.active and reader.article is not None and reader.page_url.toString() == self.url

    def show(self):
        self._update_card()
        self.readers = [r for r in self.readers if not sip.isdeleted(r)]
        for reader in self.readers:
            here = self.reading(reader)
            reader.listen_btn.setText("Listen" if not here else "Resume" if self.paused else "Pause")
            if here or getattr(reader, "_listen_marked", False):
                reader._listen_marked = here
                reader.view.page().runJavaScript(
                    MARK.replace("INDEX", str(self.at if here else -1)).replace("FOLLOW", json.dumps(not self.paused)),
                    WORLD)

    def _update_card(self):
        card = self.card
        if card is None or sip.isdeleted(card):
            return
        if not self.active:
            card.hide()
            return
        import qtawesome as qta
        theme = self.window.theme
        card.set_state(self.title or "Listening", minutes_left(self.sentences, self.at),
                       qta.icon("ph.headphones", color=theme.text), self.paused,
                       next_block(self.sentences, self.at) is not None, theme.text)
        card.show()

    def go_to_tab(self):
        """Back to the article, in Reader."""
        window = self.window
        tab = window.store.find_tab(self.tab_id)
        if tab is None:
            back = getattr(self.source, "back_to_article", None)
            if back is not None and not sip.isdeleted(self.source):
                back()  # (it's in a Little window)
            return
        window.activate_tab(tab)
        if window._current_view() is not None and not window.reader.isVisible():
            window.toggle_reader()

    def show_menu(self, pos):
        self.build_menu().exec(pos)

    def build_menu(self):
        b = self.window
        menu = b._menu()
        b._act(menu, "ph.arrow-square-out", "Go to Article", self.go_to_tab)
        b._act(menu, "ph.play" if self.paused else "ph.pause", "Play" if self.paused else "Pause", self.toggle)
        speed = b._submenu(menu, "ph.gauge", "Speed")
        now = float(b.store.settings.get(RATE_SETTING, 0.0))
        for name, rate in RATES:
            act = speed.addAction(name, lambda r=rate: self.choose_rate(r))
            act.setCheckable(True)
            act.setChecked(rate == now)
        voices = self.voices()
        if voices:
            current = self._engine().voice().name()
            pick = b._submenu(menu, "ph.user-circle", "Voice")
            for voice in voices:
                act = pick.addAction(voice.name(), lambda n=voice.name(): self.choose_voice(n))
                act.setCheckable(True)
                act.setChecked(voice.name() == current)
        menu.addSeparator()
        b._act(menu, "ph.stop", "Stop", self.stop)
        return menu


class ListenFeature(Feature):
    name = "listen"

    def __init__(self, window):
        super().__init__(window)
        self.listener = Listener(window)
        self._wanted = None  # (a Reader on its way up, to be read as soon as it's there)

    def ready(self):
        self.reader_made(self.window.reader)

    def reader_made(self, reader):
        self.listener.readers.append(reader)
        reader.view.loadFinished.connect(lambda _ok, r=reader: self._shown(r))

    def _shown(self, reader):
        """A Reader finished drawing its article (or drew it again: another size, another theme)."""
        if sip.isdeleted(reader) or reader.article is None:
            return
        if self._wanted is reader:
            self._wanted = None
            self._start(reader)
        elif self.listener.reading(reader):
            self._collect(reader, lambda _found: self.listener.show())  # (its places, for the marks)
        else:
            reader.listen_btn.setText("Listen")

    def not_shown(self, reader):
        """There was no article for it after all: the next one opened there isn't read out unasked."""
        if self._wanted is reader:
            self._wanted = None

    def listen_in(self, reader, open_reader):
        """A Little window's page: read by its own Reader, opened first (`open_reader`) if it isn't up."""
        if reader.isVisible():
            self.toggle(reader)
        else:
            self._wanted = reader
            open_reader()

    def page_moved(self, old, new):
        """The page being read is a tab now, not a Little window's: still read, and Go to Article finds it there."""
        if self.listener.active and self.listener.tab_id == old.id:
            self.listener.tab_id = new.id

    def _collect(self, reader, then):
        lang = json.dumps(article_language(reader.article))
        reader.view.page().runJavaScript(COLLECT.replace("LANG", lang), WORLD, then)

    def _start(self, reader):
        def got(found):
            if sip.isdeleted(reader) or reader.article is None:
                return
            if not isinstance(found, list) or not found:
                self.window.toast("There's nothing here to read aloud")
                return
            self.listener.start(reader, found)
        self._collect(reader, got)

    def toggle(self, reader):
        """Reader's button: this article, read; or paused, and on again."""
        if self.listener.reading(reader):
            self.listener.toggle()
        else:
            self._start(reader)

    def listen(self):
        """The menu's and ⌘T's: the page you're on, in Reader."""
        window, tab = self.window, self.window.current_tab
        view = getattr(tab, "view", None)
        if view is not None and hasattr(view, "listen_btn"):
            self.toggle(view)  # (a kept article's tab: Reader itself)
        elif window.reader.is_open_for(tab):
            self.toggle(window.reader)
        elif window._current_view() is not None:
            self._wanted = window.reader
            window.toggle_reader()  # (says so itself if there's no article here)
        elif self.listener.active:
            self.listener.toggle()

    def sidebar_cards(self):
        self.listener.card = NowPlayingCard(self.listener)
        self.listener.card.next_btn.setToolTip("Next paragraph")
        return [self.listener.card]

    def commands(self):
        return [("Listen to This Page", "ph.headphones", self.listen)] + \
            ([("Stop Listening", "ph.stop", self.listener.stop)] if self.listener.active else [])

    def menus(self, add, menus, bar):
        add(menus["View"], "Listen to This Page", KEYS, self.listen)

    def theme_changed(self):
        self.listener._update_card()

    def tab_shown(self, tab):
        if self._wanted is not None and not self.window.reader.isVisible():
            self._wanted = None  # (you went elsewhere before it came up)

    def tab_closed(self, tab):
        if self.listener.active and tab.id == self.listener.tab_id:
            self.listener.stop()

    def put_away(self):
        if self.listener.active and not self.listener.paused:
            self.listener.toggle()  # (the window's closed: nothing goes on talking)

    def shutdown(self):
        self.listener.stop()


FEATURE = ListenFeature

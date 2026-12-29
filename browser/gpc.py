# Global Privacy Control (globalprivacycontrol.org): each site's told not to sell or share what it learns of you. Some
# places' laws have sites honor it (California's and Colorado's among them); elsewhere it's a request. It's two things, as
# the standard has it: a header with every request (adblock.py adds it, private windows' too), and
# navigator.globalPrivacyControl for a page's own scripts. On from the start, as rejecting cookie banners is.

from . import webengine

SETTING = "privacy_signal"
HEADER = b"Sec-GPC"
NAME = "eclipse-gpc"
SOURCE = """
(() => {
  if (!/^https?:$/.test(location.protocol) || 'globalPrivacyControl' in Navigator.prototype) return;
  const get = {get globalPrivacyControl() { return true; }};
  Object.defineProperty(Navigator.prototype, 'globalPrivacyControl',
    {get: Object.getOwnPropertyDescriptor(get, 'globalPrivacyControl').get, enumerable: true, configurable: true});
})();
"""


def on(settings) -> bool:
    return settings.get(SETTING, True) is not False


def install(profile, settings):
    """The page's half, put in (or taken out of) the pages a profile opens from now on."""
    scripts = profile.scripts()
    for old in scripts.find(NAME):
        scripts.remove(old)
    if on(settings):
        scripts.insert(webengine.script(NAME, SOURCE, world=webengine.THEIRS, frames=True))

# Passkeys Eclipse keeps itself: a WebAuthn authenticator in the browser, like Chrome's passkeys in Google
# Password Manager.
#
# Each passkey is a P-256 key pair made for one site (its "relying party") and one account. The private key
# lives in the Keychain, where only Eclipse can read it (secure_store.py); what it's for (site, account name,
# when it was made) in passkeys/passkeys.json in the data folder. Signing happens here, in the browser; a page
# only ever gets the signature, and only for its own site, which is the address Qt says the page is at, never
# what the page says.
#
# With a recovery PIN (recovery.py), passkeys/vault.json is a copy of every private key, sealed with the key
# made from the PIN, and it goes into backups: the PIN brings your passkeys back on another Mac. (Sync can carry
# them too, sealed the same way: passkey_sync.py. passkeys/removed.json is which ones were let go, for that.)

import base64
import hashlib
import hmac
import json
import os
import re
import struct
import time

from PyQt6.QtCore import QUrl

from . import recovery, secure_store, storage

ES256 = -7  # (COSE's number for ECDSA P-256 with SHA-256: the one algorithm Eclipse's passkeys use)
AAGUID = bytes(16)  # (no attestation: a site can't tell which authenticator made it, as with most passkeys)
KEY_ACCOUNT = "passkey:{}"  # the Keychain entry for a passkey's private key
SEAL = b"eclipse-passkeys-v2"

UP, UV, BE, BS, AT = 0x01, 0x04, 0x08, 0x10, 0x40  # authenticator data flags: present, verified, backup
                                                    # eligible, backed up, credential included

# Domains under which anyone can register a name (so a site can't claim one as its own): the common two-part
# ones, and hosting services that give each customer a name under theirs (so evil.neocities.org can't use
# neocities.org's passwords or passkeys). (The full Public Suffix List isn't here; a site claiming "co.uk" is refused, one claiming the rare
# suffix missing from this list would still need you to approve the passkey on its own page.)
PUBLIC_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "ltd.uk", "plc.uk", "net.uk", "com.au", "net.au", "org.au",
    "edu.au", "gov.au", "co.nz", "org.nz", "co.jp", "ne.jp", "or.jp", "ac.jp", "co.kr", "or.kr", "com.br",
    "net.br", "org.br", "com.cn", "net.cn", "org.cn", "com.mx", "com.ar", "com.tr", "co.in", "net.in", "org.in",
    "co.za", "com.sg", "com.hk", "com.tw", "co.il", "github.io", "gitlab.io", "pages.dev", "netlify.app",
    "vercel.app", "herokuapp.com", "appspot.com", "web.app", "firebaseapp.com", "blogspot.com", "azurewebsites.net",
    "cloudfront.net", "workers.dev", "fly.dev", "onrender.com", "glitch.me", "repl.co",
    # More countries' second levels
    "com.pl", "net.pl", "org.pl", "com.es", "org.es", "com.pt", "com.gr", "com.ru", "org.ru", "com.ua", "co.at",
    "or.at", "co.hu", "com.ro", "co.id", "or.id", "web.id", "com.my", "org.my", "com.ph", "com.vn", "com.pk",
    "com.bd", "com.eg", "com.sa", "com.ng", "co.ke", "com.co", "com.pe", "com.ve", "com.uy", "com.ec", "co.th",
    "in.th", "ac.nz", "gen.nz", "net.nz", "id.au", "asn.au", "qc.ca", "on.ca", "bc.ca", "ab.ca", "co.no",
    "gov.in", "ac.in", "edu.cn", "gov.cn", "ac.za", "org.za", "gov.za", "ac.il", "org.il", "gob.mx", "org.mx",
    "edu.mx", "gov.br", "edu.br", "co.ve", "com.nz",
    # Hosting where each customer gets a name under the company's
    "neocities.org", "myshopify.com", "ngrok.io", "ngrok-free.app", "ngrok.app", "s3.amazonaws.com",
    "elasticbeanstalk.com", "amplifyapp.com", "awsapps.com", "cloudfunctions.net", "run.app", "r.appspot.com",
    "azurestaticapps.net", "azureedge.net", "trafficmanager.net", "windows.net", "blob.core.windows.net",
    "web.core.windows.net", "digitaloceanspaces.com", "ondigitalocean.app", "railway.app", "up.railway.app",
    "deno.dev", "surge.sh", "now.sh", "bitbucket.io", "readthedocs.io", "wordpress.com", "tumblr.com",
    "substack.com", "wixsite.com", "weebly.com", "squarespace.com", "webflow.io", "carrd.co", "notion.site",
    "framer.app", "framer.website", "pythonanywhere.com", "replit.app", "replit.dev", "codesandbox.io",
    "csb.app", "stackblitz.io", "github.dev", "githubpreview.dev", "app.github.dev", "gitpod.io",
    "duckdns.org", "dyndns.org", "no-ip.org", "ddns.net", "hopto.org", "freemyip.com", "loca.lt",
    "trycloudflare.com", "pages.github.com", "githubusercontent.com", "sharepoint.com", "translate.goog",
    "blogspot.co.uk", "000webhostapp.com", "fandom.com", "medium.com", "hashnode.dev", "itch.io", "bandcamp.com",
}


# --- Encoding ------------------------------------------------------------------------------------------

def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def cbor(value) -> bytes:
    """CBOR, for the few kinds WebAuthn uses (canonical: maps keep the order given, which callers make so)."""
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        for size, code in ((1, 24), (2, 25), (4, 26), (8, 27)):
            if n < 1 << (8 * size):
                return bytes([major << 5 | code]) + n.to_bytes(size, "big")
        raise ValueError("too big")
    if isinstance(value, bool):
        return b"\xf5" if value else b"\xf4"
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, str):
        data = value.encode()
        return head(3, len(data)) + data
    if isinstance(value, (list, tuple)):
        return head(4, len(value)) + b"".join(cbor(v) for v in value)
    if isinstance(value, dict):
        return head(5, len(value)) + b"".join(cbor(k) + cbor(v) for k, v in value.items())
    raise TypeError(type(value))


def cose_key(public: "ec.EllipticCurvePublicKey") -> bytes:
    numbers = public.public_numbers()
    return cbor({1: 2, 3: ES256, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})


# --- Sites ---------------------------------------------------------------------------------------------

def secure(origin_url) -> bool:
    """Whether a page may use passkeys at all: https, or http on this Mac (as browsers allow)."""
    scheme, host = origin_url.scheme(), origin_url.host().lower()
    return scheme == "https" or (scheme == "http" and (host == "localhost" or host.endswith(".localhost")))


def rp_id_allowed(rp_id: str, host: str) -> bool:
    """Whether a page at `host` may make or use passkeys for `rp_id`: its own name, or a domain it's part of
    (accounts.example.com may use example.com), but never a suffix anyone can register under."""
    rp_id, host = (rp_id or "").lower().strip("."), host.lower().strip(".")
    if not rp_id or not host:
        return False
    if rp_id == host:
        return True
    return host.endswith("." + rp_id) and "." in rp_id and rp_id not in PUBLIC_SUFFIXES


def host_of(url) -> str:
    """The site's name as the web writes it (bücher.example is xn--bcher-kva.example there, and in what's signed)."""
    return url.host(QUrl.ComponentFormattingOption.EncodeUnicode).lower()


def origin_of(url) -> str:
    port = url.port()
    default = {"https": 443, "http": 80}.get(url.scheme())
    host = host_of(url)
    return f"{url.scheme()}://{f'[{host}]' if ':' in host else host}" + (f":{port}" if port not in (-1, default) else "")


def client_data(kind: str, challenge: str, origin: str, top: str | None = None) -> bytes:
    """clientDataJSON, as browsers write it (that order, no spaces): made here, with the real origin. `top`: asked
    from a frame inside another site's page, that page's origin (the site can then refuse it)."""
    data = {"type": f"webauthn.{kind}", "challenge": challenge, "origin": origin, "crossOrigin": top is not None}
    if top is not None:
        data["topOrigin"] = top
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()


# --- One company's other domains ("related origins": WebAuthn 3, 5.11) ------------------------------------

MAX_LABELS = 5  # (how many differently named domains a list may cover: the rest of it is ignored)


def related_address(rp_id: str) -> str | None:
    """Where a site lists the other domains that may use its passkeys, or None if it's no public site's name (a
    page chose it: it's only ever a plain domain name here, never an address of its own making)."""
    if len(rp_id) > 253 or not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+", rp_id) \
            or rp_id.rsplit(".", 1)[1].isdigit() or rp_id in PUBLIC_SUFFIXES:
        return None
    return f"https://{rp_id}/.well-known/webauthn"


def _label(host: str) -> str:
    """The name someone registered: "example" of www.example.co.uk."""
    parts = host.split(".")
    suffix = 2 if ".".join(parts[-2:]) in PUBLIC_SUFFIXES else 1
    return parts[-suffix - 1] if len(parts) > suffix else ""


def related(body: bytes, origin: str) -> bool:
    """Whether the site's list names `origin`. Anything wrong with it: no."""
    try:
        listed = json.loads(body)["origins"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return False
    if not isinstance(listed, list) or not all(isinstance(o, str) for o in listed):
        return False
    seen = set()
    for item in listed:
        url = QUrl(item)
        label = _label(host_of(url)) if url.isValid() and url.scheme() == "https" else ""
        if not label or (len(seen) >= MAX_LABELS and label not in seen):
            continue
        if origin_of(url) == origin:
            return True
        seen.add(label)
    return False


# --- The passkeys --------------------------------------------------------------------------------------

def _folder():
    return storage.private_folder(storage.data_dir() / "passkeys")


UNREADABLE = "Your passkeys' list can't be read, so nothing's been changed: try again after restarting Eclipse"


def _list_path():
    return storage.data_dir() / "passkeys" / "passkeys.json"


def _read_list() -> dict | None:
    """The list, or None if there's none. One that can't be read is left where it is (set aside, as other files are,
    every passkey went from Eclipse at once, the next one made wrote a list of just itself, and a PIN change then
    dropped every other passkey's key from the recovery copy): ValueError."""
    try:
        return json.loads(_list_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise ValueError(UNREADABLE) from error


def _list_readable() -> bool:
    try:
        _read_list()
        return True
    except ValueError:
        return False


def all_passkeys() -> list[dict]:
    try:
        return (_read_list() or {}).get("passkeys", [])
    except ValueError:
        return []  # (none offered till it can be read: but nothing written over it, _save_list)


def _save_list(passkeys):
    if not _list_readable():
        raise OSError(UNREADABLE)
    storage.write_json(_folder() / "passkeys.json", {"version": 1, "passkeys": passkeys}, private=True)


def for_site(rp_id: str, allowed: list[str] | None = None) -> list[dict]:
    """This site's passkeys (only the ones it listed, if it listed some), most recently used first."""
    found = [p for p in all_passkeys() if p["rp_id"] == rp_id and (not allowed or p["id"] in allowed)]
    return sorted(found, key=lambda p: p.get("last_used") or p.get("created", 0), reverse=True)


def _private_key(passkey) -> "ec.EllipticCurvePrivateKey | None":
    from cryptography.hazmat.primitives import serialization
    stored = secure_store.load(KEY_ACCOUNT.format(passkey["id"]))
    if not stored:
        return None
    try:
        return serialization.load_der_private_key(stored, None)
    except ValueError:
        return None


def has_key(passkey) -> bool:
    return secure_store.load(KEY_ACCOUNT.format(passkey["id"])) is not None


PRF_LABEL = b"eclipse-passkey-prf-v1"  # (never change it: what sites locked with these secrets would stay locked)


def prf(private, credential_id: str, asked: dict) -> dict:
    """The PRF extension: a secret of the passkey's for each input a site gives (it locks your data with it, as
    password managers do). `asked`: {"first", "second"?}, base64url; the same back. Only after it's checked that
    it's you, always: the spec has one answer per passkey, the one for a verified person.

    It comes from the private key itself, not a second secret beside it: so it's in every backup and copy the key is,
    and can't be lost apart from it, leaving what the site locked closed for good."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    number = private.private_numbers().private_value.to_bytes(32, "big")
    secret = HKDF(hashes.SHA256(), 32, None, PRF_LABEL + b":" + credential_id.encode()).derive(number)
    return {name: b64url(hmac.new(secret, hashlib.sha256(b"WebAuthn PRF\0" + unb64url(asked[name])).digest(),
                                  hashlib.sha256).digest())
            for name in ("first", "second") if asked.get(name) is not None}


def create(rp_id: str, rp_name: str, user_id: str, user_name: str, display_name: str, challenge: str, origin: str,
           verified: bool, top: str | None = None, prf_asked: dict | None = None) -> dict:
    """A new passkey for the site, saved; and what the site gets back (all base64url):
    {id, clientDataJSON, attestationObject, authenticatorData, publicKey}, and {prf} if it gave PRF inputs."""
    from cryptography.hazmat.primitives import serialization  # (here, not at launch: it takes a moment to load)
    from cryptography.hazmat.primitives.asymmetric import ec
    if not _list_readable():
        raise OSError(UNREADABLE)  # (before a key's kept for it in the Keychain, with nowhere to list it)
    private = ec.generate_private_key(ec.SECP256R1())
    credential = os.urandom(16)
    passkey = {"id": b64url(credential), "rp_id": rp_id, "rp_name": rp_name[:100], "user_id": user_id,
               "user_name": user_name[:200], "display_name": display_name[:200], "created": time.time(),
               "last_used": None}
    der = private.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    if not secure_store.store(KEY_ACCOUNT.format(passkey["id"]), der):
        raise OSError("Couldn't save the passkey in the Keychain")
    # A site saving a second passkey for the same account: the first is kept until the site shows it has this one
    # (sign_in). Replaced at once, as before, a site that then didn't register the new one (an error, the tab
    # closed) left the account with a passkey whose key was gone, and none that worked
    _save_list(all_passkeys() + [passkey])
    backed_up = add_to_vault(passkey["id"], b64url(der))
    flags = UP | (UV if verified else 0) | BE | (BS if backed_up else 0) | AT
    auth = (hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + struct.pack(">I", 0) + AAGUID +
            struct.pack(">H", len(credential)) + credential + cose_key(private.public_key()))
    spki = private.public_key().public_bytes(serialization.Encoding.DER,
                                              serialization.PublicFormat.SubjectPublicKeyInfo)
    made = {"id": passkey["id"], "clientDataJSON": b64url(client_data("create", challenge, origin, top)),
            "attestationObject": b64url(cbor({"fmt": "none", "attStmt": {}, "authData": auth})),
            "authenticatorData": b64url(auth), "publicKey": b64url(spki)}
    if prf_asked and verified:
        made["prf"] = prf(private, passkey["id"], prf_asked)
    _tell_changed()
    return made


def sign_in(passkey_id: str, challenge: str, origin: str, verified: bool, allowed: list[str] | None = None,
            top: str | None = None, prf_asked: dict | None = None) -> dict:
    """A signature from one of the site's passkeys, and what the site gets back (all base64url):
    {id, clientDataJSON, authenticatorData, signature, userHandle}, and {prf} if it gave PRF inputs.
    `allowed`: the passkeys the site said it knows (allowCredentials): naming this one, it has it, so older ones for the same account go."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    passkeys = all_passkeys()
    passkey = next(p for p in passkeys if p["id"] == passkey_id)
    private = _private_key(passkey)
    if private is None:
        raise OSError("This passkey's key isn't on this Mac: recover your passkeys with your PIN")
    data = client_data("get", challenge, origin, top)
    results = prf(private, passkey_id, prf_asked) if prf_asked and verified else None
    flags = UP | (UV if verified else 0) | BE | (BS if recovery.is_set() else 0)
    # (the counter stays 0: a passkey that's backed up can't promise to count, and sites expect that)
    auth = hashlib.sha256(passkey["rp_id"].encode()).digest() + bytes([flags]) + struct.pack(">I", 0)
    signature = private.sign(auth + hashlib.sha256(data).digest(), ec.ECDSA(hashes.SHA256()))
    passkey["last_used"] = time.time()
    _save_list(passkeys)
    if allowed and passkey_id in allowed:
        replaced(passkey, allowed)
    return {"id": passkey_id, "clientDataJSON": b64url(data), "authenticatorData": b64url(auth),
            "signature": b64url(signature), "userHandle": passkey["user_id"],
            **({"prf": results} if results is not None else {})}


def replaced(passkey: dict, allowed=()):
    """The site has `passkey` (it asked for it by name): older ones for the same account are let go, but for those it
    asked for too (one made on each of two computers, both still good there: the last copy of one could go)."""
    for old in all_passkeys():
        if (old["rp_id"], old["user_id"]) == (passkey["rp_id"], passkey["user_id"]) and old["id"] != passkey["id"] \
                and old["id"] not in allowed and old.get("created", 0) < passkey.get("created", 0):
            delete(old["id"], REPLACED)


REMOVED, REPLACED = "removed", "replaced"


def delete(passkey_id: str, why: str = REMOVED, when: float | None = None):
    """Let a passkey go. Which, and why, is remembered: one you removed goes from your other computers too, and one
    replaced here isn't brought back by theirs (they let it go themselves once the site shows it has the new one).
    `when`: you removed it on another computer, then (passed on as new, it undid a backup restored since)."""
    if not _list_readable():
        raise OSError(UNREADABLE)  # (before its key goes: it would stay listed, with nothing to sign with)
    gone = let_go()
    gone[why][passkey_id] = time.time() if when is None else when
    storage.write_json(_folder() / "removed.json", {"version": 1, **gone}, private=True)
    secure_store.delete(KEY_ACCOUNT.format(passkey_id))
    _save_list([p for p in all_passkeys() if p["id"] != passkey_id])
    remove_from_vault(passkey_id)
    _tell_changed()


def let_go() -> dict:
    """{"removed": {id: when}, "replaced": {id: when}}: the passkeys no longer here."""
    saved = storage.read_json(storage.data_dir() / "passkeys" / "removed.json") or {}
    return {why: {k: v for k, v in (saved.get(why) if isinstance(saved.get(why), dict) else {}).items()
                  if isinstance(v, (int, float))} for why in (REMOVED, REPLACED)}


changed = []  # (called when a passkey's made or let go: passkey_sync.py sends it)


def _tell_changed():
    for call in list(changed):
        call()


# --- Another computer's (passkey_sync.py) ------------------------------------------------------------------

FIELDS = ("id", "rp_id", "rp_name", "user_id", "user_name", "display_name", "created")


def for_others() -> list[dict]:
    """Every passkey here with its key, to seal for your other computers. (ValueError: the list can't be read.)"""
    found = []
    for passkey in (_read_list() or {}).get("passkeys", []):
        if (der := secure_store.load(KEY_ACCOUNT.format(passkey["id"]))) is not None:
            found.append({**{k: passkey.get(k) for k in FIELDS}, "key": b64url(der)})
    return found


def _checked_copy(data) -> tuple[dict, bytes] | None:
    """A passkey from another computer's copy, checked: (its entry here, its key), or None if it isn't one."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and len(data[k]) <= 2000
                                             for k in ("id", "rp_id", "user_id", "key")):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,200}", data["id"]) or not data["rp_id"]:
        return None
    try:
        der = unb64url(data["key"])
        key = serialization.load_der_private_key(der, None)
    except (ValueError, TypeError):
        return None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        return None
    created = data.get("created")
    entry = {k: str(data.get(k) or "")[:200] for k in ("rp_name", "user_name", "display_name")}
    return {"id": data["id"], "rp_id": data["rp_id"], "user_id": data["user_id"], **entry,
            "created": created if isinstance(created, (int, float)) else time.time(), "last_used": None}, der


def readable() -> bool:
    return _list_readable()


def take_in(theirs: list, removed: dict, known_gone=frozenset()) -> tuple[int, int, int]:
    """Another computer's passkeys, added to the ones here, and the ones you removed there let go: (added, removed, and
    how many the Keychain wouldn't take).
    Only ever added to: one that's simply missing from theirs stays here. `known_gone`: ones removed somewhere before,
    not to be added again."""
    if not _list_readable():
        return 0, 0, 0  # (nothing's touched till it can be read)
    gone = let_go()
    added = dropped = failed = 0
    here = {p["id"] for p in all_passkeys()}
    for passkey_id, when in removed.items():
        if passkey_id in here:
            delete(passkey_id, when=when)
            dropped += 1
    skip = {*gone[REMOVED], *gone[REPLACED], *removed, *known_gone}
    for data in theirs:
        found = _checked_copy(data)
        if found is None or found[0]["id"] in skip:
            continue
        passkey, der = found
        known = next((p for p in all_passkeys() if p["id"] == passkey["id"]), None)
        if known is not None and has_key(known):
            continue
        if not secure_store.store(KEY_ACCOUNT.format(passkey["id"]), der):
            failed += 1
            continue
        if known is None:
            _save_list(all_passkeys() + [passkey])
        add_to_vault(passkey["id"], b64url(der))
        added += 1
    return added, dropped, failed


# --- The recovery copy -----------------------------------------------------------------------------------

def _vault_path():
    return storage.data_dir() / "passkeys" / "vault.json"


def _open_vault(key: bytes | None) -> dict:
    saved = storage.read_json(_vault_path())
    if not saved or key is None:
        return {}
    try:
        return json.loads(recovery.unseal(key, saved, SEAL))
    except Exception:  # (sealed with another key: nothing to keep from it)
        return {}


def _write_vault(key: bytes, keys: dict):
    storage.write_json(_folder() / "vault.json", {"version": 2, **recovery.seal(key, json.dumps(keys).encode(), SEAL)},
                       private=True)


def _reseal(new: bytes, old: bytes | None):
    """The copy, sealed with a new key: every passkey on this Mac, and any in the old copy that aren't here."""
    keys = _open_vault(old)
    for passkey in all_passkeys():
        if (der := secure_store.load(KEY_ACCOUNT.format(passkey["id"]))) is not None:
            keys[passkey["id"]] = b64url(der)
    if _list_readable():
        keys = {k: v for k, v in keys.items() if any(p["id"] == k for p in all_passkeys())}
    _write_vault(new, keys)  # (a list that can't be read: every key in the copy kept, none dropped as unlisted)


def _vault_opens(key: bytes) -> bool:
    """Whether `key` opens the copy (or there's none yet): one it doesn't is a backup's, waiting for its PIN, and
    written over, its passkeys would be gone."""
    saved = storage.read_json(_vault_path())
    if not saved:
        return True
    try:
        recovery.unseal(key, saved, SEAL)
        return True
    except Exception:
        return False


def add_to_vault(passkey_id: str, der_b64: str) -> bool:
    key = recovery.key()
    if key is None or not _vault_opens(key):
        return False
    keys = _open_vault(key)
    keys[passkey_id] = der_b64
    _write_vault(key, keys)
    return True


def remove_from_vault(passkey_id: str):
    if (key := recovery.key()) is not None and _vault_opens(key):
        keys = _open_vault(key)
        keys.pop(passkey_id, None)
        _write_vault(key, keys)


def missing() -> list[dict]:
    """Passkeys listed here whose key isn't on this Mac (restored from a backup): the PIN brings them back."""
    return [p for p in all_passkeys() if not has_key(p)]


def _restore(key: bytes) -> int:
    keys = _open_vault(key)
    brought = 0
    for passkey in missing():
        if keys.get(passkey["id"]):
            brought += bool(secure_store.store(KEY_ACCOUNT.format(passkey["id"]), unb64url(keys[passkey["id"]])))
    # And ones made here while the PIN still needed entering (kept out of the copy then, not to write over it): in
    # now. Left out, they were never in it, though said to be backed up, and gone on the next Mac
    if _vault_opens(key):
        added = False
        for passkey in all_passkeys():
            if passkey["id"] not in keys and (der := secure_store.load(KEY_ACCOUNT.format(passkey["id"]))) is not None:
                keys[passkey["id"]] = b64url(der)
                added = True
        if added:
            _write_vault(key, keys)
    return brought


recovery.register(_reseal, _restore)

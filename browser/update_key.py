# The public half of the key Eclipse's Linux updates are signed with (Ed25519, in base64). ./run.sh --make-update-key makes
# the key and writes this; its private half stays in the maker's Keychain. With none here yet, updates aren't checked for one.
# More than one: a new key goes in beside the old for a release or two, so copies that only know the old one still update.
KEYS: tuple[str, ...] = ("n+4Wmu0RUWC+etdQWYCN69jzHMj3ArXGzBmioqcFuDY=",)

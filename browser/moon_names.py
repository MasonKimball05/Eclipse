# What a new Moon is called: one of the solar system's own moons, at random. A name isn't given out again until every one
# of them has been (to a Moon you've since removed, too).
#
# These are all the moons with a name, as of December 2026: NASA/JPL's list of the planets' and Pluto's, checked against
# Wikipedia's "List of natural satellites", and its "Minor-planet moon" for the rest. (Most known moons only have a
# number, S/2023 S 1 say; and a nickname that's only for now, Polymele's Shaun, isn't a name.) Newly named ones can be added anywhere.

import secrets

SETTING = "moon_names_given"  # (this time round: a list)

NAMES = """
    Luna,
    Phobos, Deimos,
    Io, Europa, Ganymede, Callisto, Amalthea, Himalia, Elara, Pasiphae, Sinope, Lysithea, Carme, Ananke, Leda,
    Thebe, Adrastea, Metis, Callirrhoe, Themisto, Megaclite, Taygete, Chaldene, Harpalyke, Kalyke, Iocaste,
    Erinome, Isonoe, Praxidike, Autonoe, Thyone, Hermippe, Aitne, Eurydome, Euanthe, Euporie, Orthosie, Sponde,
    Kale, Pasithee, Hegemone, Mneme, Aoede, Thelxinoe, Arche, Kallichore, Helike, Carpo, Eukelade, Cyllene, Kore,
    Herse, Dia, Eirene, Philophrosyne, Eupheme, Valetudo, Pandia, Ersa,
    Mimas, Enceladus, Tethys, Dione, Rhea, Titan, Hyperion, Iapetus, Phoebe, Janus, Epimetheus, Helene, Telesto,
    Calypso, Atlas, Prometheus, Pandora, Pan, Ymir, Paaliaq, Tarvos, Ijiraq, Suttungr, Kiviuq, Mundilfari,
    Albiorix, Skathi, Erriapus, Siarnaq, Thrymr, Narvi, Methone, Pallene, Polydeuces, Daphnis, Aegir, Bebhionn,
    Bergelmir, Bestla, Farbauti, Fenrir, Fornjot, Hati, Hyrrokkin, Kari, Loge, Skoll, Surtur, Anthe, Jarnsaxa,
    Greip, Tarqeq, Aegaeon, Gridr, Angrboda, Skrymir, Gerd, Eggther, Beli, Gunnlod, Thiazzi, Alvaldi, Geirrod,
    Ariel, Umbriel, Titania, Oberon, Miranda, Cordelia, Ophelia, Bianca, Cressida, Desdemona, Juliet, Portia,
    Rosalind, Belinda, Puck, Caliban, Sycorax, Prospero, Setebos, Stephano, Trinculo, Francisco, Margaret,
    Ferdinand, Perdita, Mab, Cupid,
    Triton, Nereid, Naiad, Thalassa, Despina, Galatea, Larissa, Proteus, Halimede, Psamathe, Sao, Laomedeia, Neso,
    Hippocamp,
    Charon, Nix, Hydra, Kerberos, Styx,
    Vanth, Hiʻiaka, Namaka, Weywot, Xiangliu, Dysnomia,
    Actaea, Aegis, Alexhelios, Cleoselene, Dactyl, Dimorphos, Echidna, Gorgoneion, Gǃòʼé ǃHú, Hiisi, Ilmarë,
    Juliekaibarreto, Linus, Menoetius, Nunam, Olympias, Pabu, Paha, Peneius, Petit-Prince, Phorcys, Pichi üñëm,
    Queta, Remus, Romulus, Sawiskera, Selam, Skamandrios, Somnus, Squannit, Thorondor, Tinia, Zoe, ǃHãunu,
"""
NAMES = [name for name in (" ".join(part.split()) for part in NAMES.split(",")) if name]


def next_name(settings, in_use) -> str:
    """A name for a new Moon, noted as given out in `settings`. `in_use`: those the Moons there are have."""
    kept = settings.get(SETTING)
    given = [n for n in (kept if isinstance(kept, list) else []) if n in NAMES]
    left = [n for n in NAMES if n not in given and n not in in_use]
    if not left:  # (all of them have been: round again, still not one that's in use, if there's any other)
        given = []
        left = [n for n in NAMES if n not in in_use] or NAMES
    name = secrets.choice(left)
    settings[SETTING] = [*given, name]
    return name

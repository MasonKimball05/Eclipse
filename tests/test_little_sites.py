# What's remembered for each site's Little windows.

from browser import little_sites as sites


def test_a_site_keeps_its_size_and_whether_it_opens_as_a_tab():
    settings = {}
    sites.remember_size(settings, "https://www.github.com/a/b", 700, 500)
    assert sites.size_for(settings, "https://github.com/") == (700, 500)
    assert sites.size_for(settings, "https://gist.github.com/") is None
    sites.set_opens_as_tab(settings, "https://github.com/x", True)
    assert sites.opens_as_tab(settings, "https://github.com/") and sites.size_for(settings, "https://github.com/")
    sites.set_opens_as_tab(settings, "https://github.com/x", False)
    assert settings == {sites.SETTING: {"github.com": {"size": [700, 500]}}}


def test_nothing_is_kept_for_a_page_with_no_site():
    settings = {}
    sites.remember_size(settings, "", 700, 500)
    sites.set_opens_as_tab(settings, "file:///tmp/a.html", True)
    sites.set_opens_as_tab(settings, "https://github.com", False)
    assert settings == {}
    assert sites.size_for({sites.SETTING: {"github.com": {"size": ["x", 2]}}}, "https://github.com") is None
    assert sites.size_for({sites.SETTING: ["?"]}, "https://github.com") is None


def test_the_longest_unchanged_sizes_go_first_and_tabs_never():
    settings = {}
    sites.set_opens_as_tab(settings, "https://kept.com", True)
    sites.remember_size(settings, "https://kept.com", 500, 500)
    for n in range(sites.MOST + 5):
        sites.remember_size(settings, f"https://s{n}.com", 500, 500)
    assert sites.size_for(settings, "https://s0.com") is None
    assert sites.size_for(settings, f"https://s{sites.MOST + 4}.com") == (500, 500)
    assert sites.opens_as_tab(settings, "https://kept.com") and sites.size_for(settings, "https://kept.com") is None

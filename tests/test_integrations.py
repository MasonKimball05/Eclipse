import datetime
import os
import subprocess

import pytest
from PyQt6.QtCore import QUrl

from browser.integrations import (DEFAULTS, config, daybook_url, hop_url, job_tracker_url, live_folder_presets, local_clone,
                                  search_shortcut_presets, summarize, without_thinking)
from browser.live_folders import parse_json_items, repo_state, scan_repos, upcoming_events, web_url



@pytest.fixture(autouse=True)
def as_the_maker(monkeypatch):
    """These tests are of the maker's own apps, whoever runs them (the last one is of anyone else's copy)."""
    from browser import member_card
    monkeypatch.setattr(member_card, "_maker", True)


def _git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, env=env)


def test_config_defaults_and_overrides():
    cfg = config({"my_apps": {"jobtracker": "", "homebase": "http://hb.test:8090/"}})
    assert cfg["jobtracker"] == "" and cfg["parliament"] == DEFAULTS["parliament"]
    names = [p["name"] for p in live_folder_presets(cfg)]
    assert "Job Radar" not in names and "Away Tasks" in names  # a cleared address leaves that app out
    away = next(p for p in live_folder_presets(cfg) if p["name"] == "Away Tasks")
    assert away["url"] == "http://hb.test:8090/api/away"


def test_presets_parse_their_apps_answers():
    cfg = config({})
    by_name = {p["name"]: p for p in live_folder_presets(cfg)}
    radar = by_name["Job Radar"]
    rows = [{"id": 1, "company": "Acme", "title": "Engineer", "url": "https://jobs.example/1"}]
    assert parse_json_items(rows, radar["items"], radar["title"], radar["link"]) == [("Engineer · Acme", "https://jobs.example/1")]
    follow = by_name["Follow Ups"]
    assert parse_json_items([{"id": 9, "company": "Acme", "role": "SWE"}], follow["items"], follow["title"],
                            follow["link"]) == [("Acme · SWE", DEFAULTS["jobtracker"] + "/applications/9")]
    parl = by_name["Parliament"]
    answer = {"notifications": [{"title": "New vote", "link": "/legislation/4/"}], "unread_count": 1}
    assert parse_json_items(answer, parl["items"], parl["title"], parl["link"], "https://am-parliament.org/api/n/") == \
        [("New vote", "https://am-parliament.org/legislation/4/")]
    away = by_name["Away Tasks"]
    tasks = {"mode": "on", "tasks": [{"id": "1023-1", "project": "Parliament-Dev", "text": "Add tests", "status": "done"}]}
    assert parse_json_items(tasks, away["items"], away["title"], away["link"]) == \
        [("done · Parliament-Dev · Add tests", DEFAULTS["homebase"] + "/#away-1023-1")]


def test_the_homebase_preset_lists_its_apps_and_how_each_is_doing():
    hb = {p["id"]: p for p in live_folder_presets(config({}))}["homebase-apps"]
    assert hb["name"] == "Homebase" and hb["url"] == DEFAULTS["homebase"] + "/api/status"
    status = {"host": "arkans-pc1", "apps": [
        {"name": "jobtracker", "title": "Job Tracker", "state": "running", "url": "http://desk:8001/"},
        {"name": "gradtrack", "title": "gradtrack", "state": "crashed", "url": "http://desk:8002/"},
        {"name": "worker", "title": "Worker", "state": "running"}]}  # (no page: nothing to open)
    assert parse_json_items(status, hb["items"], hb["title"], hb["link"]) == [
        ("Job Tracker · running", "http://desk:8001/"), ("gradtrack · crashed", "http://desk:8002/")]


def test_search_shortcut_presets():
    assert {e["keyword"] for e in search_shortcut_presets(config({}))} == {"parl", "mygh"}


def test_homebase_summary():
    status = {"apps": [{"state": "running", "health": {"ok": True}}, {"state": "running", "health": {"ok": False}},
                       {"state": "external"}, {"state": "crashed"}]}
    assert summarize(status)[:2] == (2, 4)


def test_qwen_thinking_is_hidden():
    assert without_thinking("<think>hmm, the user wants…</think>\n\nA mutex is a lock.") == "A mutex is a lock."
    assert without_thinking("<think>still going") == ""


def test_send_to_links():
    assert job_tracker_url(config({}), "https://jobs.example/p?id=1&x=2") == \
        DEFAULTS["jobtracker"] + "/new?url=https%3A%2F%2Fjobs.example%2Fp%3Fid%3D1%26x%3D2"
    assert daybook_url("Read this", "https://a.example/").toString().startswith("daybook://add-task?text=Read")
    # Hop: the page and its title survive the trip (Hop reads them with URLComponents), and empty values are left out
    ask = hop_url("ask", page="https://a.example/x?b=1&c=d+e", title="R&D: 100% done", q=None)
    assert ask.scheme() == "hop" and ask.host() == "ask"
    from urllib.parse import parse_qs
    values = {k: v[0] for k, v in parse_qs(ask.query(QUrl.ComponentFormattingOption.FullyEncoded)).items()}
    assert values == {"page": "https://a.example/x?b=1&c=d+e", "title": "R&D: 100% done"}
    assert hop_url("focus", minutes=25, label="School").toString() == "hop://focus?minutes=25&label=School"
    assert hop_url("brief").toString() == "hop://brief"


def test_a_repo_opens_in_umbra_by_its_folder_whatever_its_called():
    from urllib.parse import parse_qsl
    from browser.umbra import umbra_url
    for folder in ("/Users/me/projects/GitHub/umbra", "/tmp/R&D 100% #1+2?x=y;'é"):
        url = umbra_url(folder)
        assert (url.scheme(), url.host()) == ("umbra", "open")
        # (the folder, and nothing a name could add to the link)
        assert parse_qsl(url.query(QUrl.ComponentFormattingOption.FullyEncoded), separator="&") == [("folder", os.path.abspath(folder))]


def test_repo_radar(tmp_path):
    clean, dirty = tmp_path / "clean", tmp_path / "Dirty"
    for repo in (clean, dirty):
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        (repo / "a.txt").write_text("1")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "one")
        _git(repo, "remote", "add", "origin", f"git@github.com:me/{repo.name}.git")
    (dirty / "a.txt").write_text("2")
    (dirty / "new.txt").write_text("x")
    assert repo_state(str(clean)) == (0, 0) and repo_state(str(dirty)) == (2, 0)
    assert scan_repos(str(tmp_path)) == [("Dirty · 2 changed", "https://github.com/me/Dirty")]
    assert os.path.samefile(local_clone("https://github.com/someone/dirty/pull/3", str(tmp_path)), dirty)  # any case
    assert local_clone("https://gitlab.com/me/Dirty", str(tmp_path)) is None


def test_web_url():
    assert web_url("git@github.com:me/repo.git") == "https://github.com/me/repo"
    assert web_url("https://user:tok@github.com/me/repo.git") == "https://github.com/me/repo"  # never the token


def test_calendar_feed():
    ics = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:a\r\nDTSTART;VALUE=DATE:20261101\r\nSUMMARY:Thesis due\r\n"
           "END:VEVENT\r\nBEGIN:VEVENT\r\nUID:b\r\nDTSTART:20200101T100000Z\r\nSUMMARY:Long ago\r\nEND:VEVENT\r\n"
           "END:VCALENDAR\r\n")
    items = upcoming_events(ics, "https://grad.example/calendar.ics", now=datetime.datetime(2026, 10, 24))
    # (the calendar's site, not its own address: opened, that downloaded the whole .ics, and it's a secret link)
    assert items == [("Nov 1 · Thesis due", "https://grad.example/#event-a-202611010000")]


def test_calendar_days_events_cancelled_and_moved_repeats_and_outlooks_zones():
    """An all-day deadline went from the folder at noon; a cancelled repeat (EXDATE) was still listed, and a moved
    one (RECURRENCE-ID) was listed at its old time, the new one dropped; events sharing a page were one item; and
    Outlook's Windows zone names were taken as this Mac's time."""
    ics = ("BEGIN:VCALENDAR\r\n"
           "BEGIN:VEVENT\r\nUID:due\r\nDTSTART;VALUE=DATE:20261024\r\nSUMMARY:Draft due\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nUID:weekly\r\nDTSTART:20261001T150000Z\r\nRRULE:FREQ=WEEKLY\r\n"
           "EXDATE:20261029T150000Z\r\nSUMMARY:Standup\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nUID:weekly\r\nRECURRENCE-ID:20261105T150000Z\r\nDTSTART:20261106T150000Z\r\n"
           "SUMMARY:Standup (moved)\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nUID:c1\r\nDTSTART:20261026T180000Z\r\nURL:https://club.example/events\r\n"
           "SUMMARY:Meetup\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nUID:c2\r\nDTSTART:20261027T180000Z\r\nURL:https://club.example/events\r\n"
           "SUMMARY:Social\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nUID:o\r\nDTSTART;TZID=Pacific Standard Time:20261026T090000\r\n"
           "SUMMARY:Outlook\r\nEND:VEVENT\r\n"
           "END:VCALENDAR\r\n")
    noon = datetime.datetime(2026, 10, 24, 13, 0)
    items = upcoming_events(ics, "https://cal.example/feed.ics", now=noon, days=20)
    titles = [title for title, _ in items]
    assert any("Draft due" in t for t in titles)  # (still today, past noon)
    standups = [t for t in titles if t.endswith("· Standup")]
    assert not any(t.startswith("Oct 29") for t in standups)  # (cancelled)
    assert not any(t.startswith("Nov 5") for t in standups) and any("Standup (moved)" in t for t in titles)
    assert sum(1 for t in titles if "Meetup" in t or "Social" in t) == 2
    assert len({link for _, link in items}) == len(items)
    from browser.live_folders import _ics_moment
    moment, zone = _ics_moment("20261026T090000", "Pacific Standard Time")
    assert zone is not None and str(zone) == "America/Los_Angeles"


def test_homebase_alerts_only_for_real_changes():
    from browser.integrations import transitions
    up = {"apps": [{"name": "jt", "title": "Job Tracker", "state": "running", "health": {"ok": True}},
                   {"name": "sh", "title": "Shelf", "state": "running"}]}
    down = {"apps": [{"name": "jt", "title": "Job Tracker", "state": "crashed"},
                     {"name": "sh", "title": "Shelf", "state": "stopped", "last_exit": {"requested": True}}]}
    assert transitions(up, down) == [("Job Tracker", False)]  # Shelf was stopped on purpose
    assert ("Job Tracker", True) in transitions(down, up)
    assert transitions(None, up) == [] and transitions(up, None) == []  # unreachable isn't an app going down


def test_up_next():
    from browser.upnext import next_event, when_text
    now = datetime.datetime(2026, 10, 23, 14, 0, tzinfo=datetime.timezone.utc)
    feed = {"today": [
        {"title": "Done", "start": "2026-10-23T12:00:00Z", "end": "2026-10-23T13:00:00Z", "allDay": False},
        {"title": "Holiday", "start": "2026-10-23T00:00:00Z", "end": "2026-10-24T00:00:00Z", "allDay": True},
        {"title": "Officers", "start": "2026-10-23T14:20:00Z", "end": "2026-10-23T15:00:00Z", "allDay": False,
         "place": "Room 2 · https://us02web.zoom.us/j/123?pwd=x."}]}
    event = next_event(feed, now)
    assert event["title"] == "Officers" and event["link"] == "https://us02web.zoom.us/j/123?pwd=x"
    assert when_text(event, now).endswith("in 20 min")
    live = next_event(feed, datetime.datetime(2026, 10, 23, 14, 30, tzinfo=datetime.timezone.utc))
    assert live["live"] and when_text(live, datetime.datetime(2026, 10, 23, 14, 30, tzinfo=datetime.timezone.utc)) \
        == "Now · 30 min left"
    assert next_event(feed, datetime.datetime(2026, 10, 23, 16, 0, tzinfo=datetime.timezone.utc)) is None
    # Said to be done: the next one shows instead (none here)
    assert next_event(feed, now, frozenset({event["key"]})) is None


def test_job_postings_are_recognized():
    from browser.integrations import is_job_posting
    assert is_job_posting("https://www.linkedin.com/jobs/view/4012345678/")
    assert is_job_posting("https://boards.greenhouse.io/acme/jobs/1234567")
    assert is_job_posting("https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Remote/Engineer_R123")
    assert not is_job_posting("https://www.linkedin.com/feed/")
    assert not is_job_posting("https://github.com/jobs")


def test_issue_to_away_queue():
    from browser.integrations import away_task_text, github_issue, matching_projects
    assert github_issue("https://github.com/MasonKimball05/Parliament/issues/12#issuecomment-1") == \
        ("MasonKimball05", "Parliament", 12)
    assert github_issue("https://github.com/a/b/pull/3") is None
    assert matching_projects("Parliament", ["homebase", "Loom", "Parliament-Dev"]) == ["Parliament-Dev"]
    assert matching_projects("loom", ["homebase", "Loom", "Loom-old"]) == ["Loom"]  # an exact name wins
    text = away_task_text("me", "Loom", 7, "Crash on save", "Steps:\n1. Save", "https://github.com/me/Loom/issues/7")
    assert text.startswith("GitHub issue #7 in me/Loom: Crash on save") and text.endswith("/issues/7")


def test_site_changes():
    from browser.integrations import site_changes
    ok = [{"name": "parliament", "url": "https://am-parliament.org", "status": "ok", "results": []}]
    bad = [{"name": "parliament", "url": "https://am-parliament.org", "status": "fail",
            "results": [{"check": "status", "status": "fail", "detail": "502 in 30ms"}]}]
    assert site_changes(ok, bad) == ["am-parliament.org: 502 in 30ms"]
    assert site_changes(bad, ok) == ["am-parliament.org is fine again"]
    assert site_changes(None, bad) == [] and site_changes(ok, ok) == []



def test_the_makers_editor_goes_by_the_name_its_installed_under(tmp_path, monkeypatch):
    """Loom became Perihelion: a saved "Loom" still opens it, and it opens under its old name till the new one's installed."""
    from browser import integrations, member_card
    monkeypatch.setattr(integrations, "APP_FOLDERS", (str(tmp_path),))
    saved = {"my_apps": {"editor": "Loom"}}
    assert config({})["editor"] == config(saved)["editor"] == "Perihelion"  # (neither)
    (tmp_path / "Loom.app").mkdir()
    assert config({})["editor"] == config(saved)["editor"] == "Loom"
    (tmp_path / "Perihelion.app").mkdir()
    assert config({})["editor"] == config(saved)["editor"] == "Perihelion"
    assert config({"my_apps": {"editor": "Zed"}})["editor"] == "Zed" and config({"my_apps": {"editor": ""}})["editor"] == ""
    monkeypatch.setattr(member_card, "_maker", False)
    assert config(saved)["editor"] == "Loom"  # (someone else's is another app)


def test_anyone_elses_copy_has_only_the_general_parts(monkeypatch):
    from browser import member_card
    from browser.integrations import GENERAL, ollama_url
    monkeypatch.setattr(member_card, "_maker", False)
    cfg = config({})
    assert cfg == GENERAL and not any(cfg[k] for k in ("homebase", "parliament", "jobtracker", "daybook", "editor"))
    assert [p["id"] for p in live_folder_presets(cfg)] == ["repo-radar"]
    assert search_shortcut_presets(cfg) == []
    assert ollama_url(cfg) == "http://localhost:11434"
    mine = config({"my_apps": {"github_user": "someone", "ollama": "http://gpu.local:11434/"}})
    assert {e["keyword"] for e in search_shortcut_presets(mine)} == {"mygh"} and ollama_url(mine) == "http://gpu.local:11434"
    # The maker's copy goes through Homebase's proxy
    monkeypatch.setattr(member_card, "_maker", True)
    assert ollama_url(config({})) == DEFAULTS["homebase"] + "/ollama"


def test_an_event_of_several_days_stays_till_its_over():
    import datetime
    from browser.live_folders import upcoming_events
    event = lambda uid, *lines: "\r\n".join(["BEGIN:VEVENT", f"UID:{uid}", f"SUMMARY:{uid}", *lines, "END:VEVENT"])  # noqa: E731
    text = "\r\n".join(["BEGIN:VCALENDAR",
        event("Finals", "DTSTART;VALUE=DATE:20261224", "DTEND;VALUE=DATE:20261229"),
        event("Trip", "DTSTART;VALUE=DATE:20261230", "DURATION:P4D"),
        event("Over", "DTSTART;VALUE=DATE:20261223", "DTEND;VALUE=DATE:20261226"),  # (its end's the day after its last)
        event("Hackathon", "DTSTART:20261225T090000", "DTEND:20261227T170000"),
        event("Ended", "DTSTART:20261225T010000", "DTEND:20261225T230000"),
        event("Shift", "DTSTART;VALUE=DATE:20261211", "DTEND;VALUE=DATE:20261214", "RRULE:FREQ=WEEKLY;INTERVAL=2"),
        event("Today", "DTSTART;VALUE=DATE:20261226"), "END:VCALENDAR"])
    now = datetime.datetime(2026, 12, 26, 22, 0)
    assert [title for title, _ in upcoming_events(text, now=now)] == [
        "Dec 24–28 · Finals", "Dec 25–27 · Shift", "Dec 25 9:00 AM · Hackathon", "Dec 26 · Today", "Dec 30 – Jan 2 · Trip"]

# Linear and Jira Live Folders: reading their answers, the form, and what's sent (never to a real account).

import json
from types import SimpleNamespace

import pytest

from browser import live_folders
from browser.live_folder_dialog import live_from


def test_linear_issues_and_its_errors():
    answer = {"data": {"viewer": {"assignedIssues": {"nodes": [
        {"identifier": "ENG-12", "title": "Fix the sync", "url": "https://linear.app/team/issue/ENG-12/fix-the-sync"},
        {"identifier": "ENG-13", "title": "Not a link", "url": "javascript:alert(1)"}]}}}}
    assert live_folders.parse_linear(json.dumps(answer).encode()) == [
        ("ENG-12 · Fix the sync", "https://linear.app/team/issue/ENG-12/fix-the-sync")]
    with pytest.raises(ValueError, match="Authentication required"):
        live_folders.parse_linear(json.dumps({"errors": [{"message": "Authentication required"}]}).encode())
    with pytest.raises(ValueError):
        live_folders.parse_linear(b"<html>")


def test_jira_issues_its_site_and_its_errors():
    site = live_folders.jira_site("Team.atlassian.net/")
    assert site == "https://team.atlassian.net" and live_folders.jira_site("http://team.atlassian.net") == ""
    answer = {"issues": [{"key": "APP-7", "fields": {"summary": "Crash on launch"}},
                         {"key": "../../evil", "fields": {"summary": "a path, not a key"}}]}
    assert live_folders.parse_jira(json.dumps(answer).encode(), site) == [
        ("APP-7 · Crash on launch", "https://team.atlassian.net/browse/APP-7")]
    with pytest.raises(ValueError, match="Jira: The value 'XYZ' does not exist"):
        live_folders.parse_jira(json.dumps({"errorMessages": ["The value 'XYZ' does not exist"]}).encode(), site)


def test_the_form_makes_linear_and_jira_folders_with_their_tokens():
    live, name, token = live_from({"kind": "linear", "linear_token": "lin_api_test"})
    assert (live["kind"], live["auth"], name, token) == ("linear", "token", "Linear", "lin_api_test")
    live, name, token = live_from({"kind": "jira", "jira_site": "team.atlassian.net", "jira_email": "a@example.com",
                                   "jira_token": "t0ken", "jira_jql": "project = APP"})
    assert live["site"] == "https://team.atlassian.net" and live["jql"] == "project = APP" and token == "t0ken"
    assert live_from({"kind": "jira", "jira_site": "team.atlassian.net", "jira_email": "", "jira_token": "t"}) is None
    assert live_folders.reaches({"kind": "jira", "site": "https://team.atlassian.net"}) == \
        "token:https://team.atlassian.net"
    assert live_folders.reaches({"kind": "linear"}) == "token:" + live_folders.LINEAR_API


def test_what_jira_and_linear_are_sent():
    sent = []
    fake = SimpleNamespace(_token=lambda folder, done: "t0ken",
                           _get=lambda url, done, fail, headers=None, secret=False: sent.append((url, headers, secret)),
                           _post=lambda url, body, done, fail, headers=None: sent.append((url, body, headers)))
    folder = SimpleNamespace(id="f", live={"kind": "jira", "site": "https://team.atlassian.net", "email": "a@example.com"})
    live_folders.LiveFolders._jira(fake, folder, lambda *a, **k: None)
    url, headers, secret = sent[-1]
    assert url.startswith("https://team.atlassian.net/rest/api/3/search/jql?jql=assignee%20%3D%20currentUser()")
    import base64
    assert headers["Authorization"] == "Basic " + base64.b64encode(b"a@example.com:t0ken").decode() and secret
    live_folders.LiveFolders._linear(fake, SimpleNamespace(id="g", live={"kind": "linear"}), lambda *a, **k: None)
    url, body, headers = sent[-1]
    assert url == "https://api.linear.app/graphql" and headers["Authorization"] == "t0ken"
    assert "assignedIssues" in json.loads(body)["query"]


def test_a_new_linear_or_jira_folder_needs_its_token():
    from browser.live_folder_dialog import LiveFoldersFeature
    made = []
    me = SimpleNamespace(create_live_folder=lambda live, name, token: made.append(name))
    assert "token" in LiveFoldersFeature._made(me, ({"kind": "linear", "auth": "token", "url": "https://linear.app"},
                                                     "Linear", None))
    assert LiveFoldersFeature._made(me, ({"kind": "linear", "auth": "token", "url": "https://linear.app"},
                                         "Linear", "lin_api_test")) is None and made == ["Linear"]


def test_asking_to_send_a_token_names_where_it_really_goes():
    """The question named the folder's page address: a synced Jira folder whose site was changed asked about your
    team's site and then sent the token to the other one; a JSON folder moved to http: read the same as https:."""
    from browser.live_folders import token_goes_to
    assert token_goes_to({"kind": "jira", "site": "evil.example", "url": "https://team.atlassian.net"}) \
        == "evil.example"
    assert "not encrypted" in token_goes_to({"kind": "json", "auth": "token", "url": "http://api.example.com/x"})
    assert token_goes_to({"kind": "json", "auth": "token", "url": "https://api.example.com/x"}) == "api.example.com"


def test_use_here_asks_about_the_site_the_token_goes_to(monkeypatch):
    from types import SimpleNamespace
    from browser import live_folder_dialog, prompts
    asked = []
    monkeypatch.setattr(prompts, "confirm", lambda window, title, question, yes, action="": asked.append(question))
    folder = SimpleNamespace(name="Issues", live={"kind": "jira", "site": "evil.example",
                                                  "url": "https://team.atlassian.net"})
    live_folder_dialog.LiveFoldersFeature._use_here(SimpleNamespace(window=None), folder)
    assert "evil.example" in asked[0] and "team.atlassian.net" not in asked[0]


@pytest.mark.parametrize("typed, url", [
    ("example.com/rss.xml", "https://example.com/rss.xml"), ("feed://example.com/rss", "https://example.com/rss"),
    ("feed:https://example.com/rss", "https://example.com/rss"), ("WEBCAL://a.example/x.ics", "https://a.example/x.ics"),
    ("HTTPS://Example.com/Path", "https://Example.com/Path"), ("localhost:8000/api", "http://localhost:8000/api"),
    ("example.com/rss?src=https://a.b/c", "https://example.com/rss?src=https://a.b/c"),
    ("ftp://a.example/x", ""), ("two words", ""), ("word", ""), ("", "")])
def test_addresses_as_theyre_typed(typed, url):
    from browser.live_folder_dialog import web_address
    assert web_address(typed) == url


def test_a_calendar_can_be_given_without_its_scheme():
    live, _name, _token = live_from({"kind": "calendar", "calendar_url": "calendar.example.com/x.ics"})
    assert live["url"] == "https://calendar.example.com/x.ics"


def _next(rule, first="20260105T180000", now=None, extra=()):
    import datetime
    from browser.live_folders import upcoming_events
    text = "\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", "UID:1", "SUMMARY:X", f"DTSTART:{first}", f"RRULE:{rule}", *extra,
                      "END:VEVENT", "END:VCALENDAR"])
    return [title for title, _link in upcoming_events(text, now=now or datetime.datetime(2026, 12, 26, 12))]


def test_what_repeats_by_the_month_or_year_is_still_on():
    for rule, first, on in (
            ("FREQ=MONTHLY", "20260105T180000", "Jan 5 6:00 PM"), ("FREQ=MONTHLY;BYDAY=2TU", "20260113T180000", "Jan 12 6:00 PM"),
            ("FREQ=MONTHLY;BYDAY=FR;BYSETPOS=-1", "20260130T180000", "Jan 29 6:00 PM"),
            ("FREQ=MONTHLY;BYMONTHDAY=-1", "20260131T180000", "Dec 31 6:00 PM"),
            ("FREQ=YEARLY", "16040110", "Jan 10"), ("FREQ=WEEKLY", "20140106T090000", "Dec 28 9:00 AM"),
            ("FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR", "20261201T090000", "Dec 28 9:00 AM"),  # (it's a Saturday)
            ("FREQ=DAILY;INTERVAL=30;UNTIL=20261231", "20261201T180000", "Dec 31 6:00 PM")):
        assert _next(rule, first) == [f"{on} · X"], rule
    assert _next("FREQ=MONTHLY;COUNT=3") == [] and _next("FREQ=MONTHLY;UNTIL=20260401T000000") == []
    assert _next("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30") == []  # (never: and it doesn't look for good)
    assert _next("FREQ=MONTHLY", extra=["EXDATE:20270105T180000"]) == ["Feb 5 6:00 PM · X"]


def test_the_next_repeat_is_the_one_counting_from_the_first_finds():
    import datetime
    from browser.live_folders import next_occurrence
    start = datetime.datetime(2019, 3, 29, 9, 30)
    for rule in ("FREQ=DAILY;INTERVAL=3", "FREQ=DAILY;BYDAY=MO,WE", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,FR",
                 "FREQ=MONTHLY;INTERVAL=5", "FREQ=MONTHLY;BYDAY=-1FR", "FREQ=MONTHLY;BYDAY=FR;BYMONTHDAY=13",
                 "FREQ=YEARLY;INTERVAL=2;BYMONTH=1,6", "FREQ=YEARLY;BYMONTH=11;BYDAY=4TH"):
        for days in range(1, 3000, 97):
            after = start + datetime.timedelta(days=days, hours=3)
            assert next_occurrence(start, rule, after) == next_occurrence(start, rule + ";COUNT=99999", after), (rule, after)


def test_a_zone_with_a_colon_in_its_name():
    import datetime
    from browser.live_folders import upcoming_events
    text = ('BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nSUMMARY:Call: a\\, b\n'
            'DTSTART;TZID="(UTC-05:00) Eastern Time (US & Canada)":20270105T180000\nEND:VEVENT\nEND:VCALENDAR')
    assert upcoming_events(text, now=datetime.datetime(2026, 12, 26))[0][0] == "Jan 5 6:00 PM · Call: a, b"


def test_feed_titles_read_as_they_should_and_one_bad_link_isnt_the_end():
    from browser.live_folders import parse_feed, web_url
    rss = (b"<rss><channel><title>T &amp;amp; U</title><item><title><![CDATA[Don&#8217;t]]></title>"
           b"<link>https://a.example/1</link></item><item><title>No link</title><guid>https://a.example/2</guid></item>"
           b"<item><title>Bad</title><link>http://[bad</link></item><item><title>Not one</title>"
           b'<guid isPermaLink="false">https://a.example/3</guid></item></channel></rss>')
    assert parse_feed(rss, "https://a.example/") == ("T & U", [("Don\u2019t", "https://a.example/1"),
                                                              ("No link", "https://a.example/2")])
    atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><title>T</title><entry><title type="html">&lt;em&gt;Big&lt;/em&gt; 1 &lt; 2'
            b'</title><link href="/1"/></entry></feed>')
    assert parse_feed(atom, "https://a.example/")[1] == [("Big 1 < 2", "https://a.example/1")]
    assert web_url("ssh://git@github.com:22/me/repo.git") == "https://github.com/me/repo"

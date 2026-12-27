"""The real constellations drawn for Constellations, and the rooms they are in the store."""
from browser import star_signs
from browser.models import Room, Store, Tab


def test_every_sign_is_whole_and_in_its_square():
    for key, (name, stars, lines) in star_signs.SIGNS.items():
        points, pairs = star_signs.shape(key)
        assert name and len(points) == len(stars)
        assert all(0 <= x <= 1 and 0 <= y <= 1 and 0 < size <= 1 for x, y, size in points), key
        assert {i for pair in pairs for i in pair} == set(range(len(stars))), key  # (no star left out of the drawing)
        when = star_signs.reached(len(points), pairs)
        assert min(when) == 0 and max(when) <= 1


def test_the_sky_is_the_right_way_round():
    # Seen from the ground, north up: east is on the left. Betelgeuse is upper left in Orion, Rigel lower right.
    points, _ = star_signs.shape("orion")
    betelgeuse, rigel = points[0], points[6]
    assert betelgeuse[0] < rigel[0] and betelgeuse[1] < rigel[1]


def test_one_not_used_yet_is_picked_while_there_are_any():
    keys = list(star_signs.SIGNS)
    assert star_signs.pick(keys[1:]) == keys[0] and star_signs.pick(keys) in keys
    assert star_signs.for_id("abc") == star_signs.for_id("abc") in keys


def test_a_room_is_its_spaces_but_never_one_of_them(qapp, tmp_path):
    store = Store(tmp_path / "session.json")
    space, other = store.spaces[:2]
    room = store.add_room("abc", "Paper", space)
    tab = Tab("https://a.example/")
    store.add_tab(tab, space=room)
    assert room not in store.spaces and room in store.everywhere and store.space("abc") is room
    room.color = "#123456"
    assert space.color == "#123456" and store.home_of(room) is space and store.rooms_in(space) == [room]
    store.move_tab(room.front, "today", space)
    store.remove_tab(room.front)
    assert store.is_front(room.front) and store.locate(room.front)[1] is room and room.front not in space.today
    tab.last_active = 0
    left = Tab("https://b.example/")
    store.add_tab(left, space=space)
    left.last_active = 0
    assert [t for t, _space in store.stale_today_tabs()] == [left]  # (a project is not tidied away)
    store.active_space_id = "abc"
    store.save()
    again = Store(store.path)
    assert isinstance(again.room("abc"), Room) and again.find_tab(tab.id) and again.active_space_id == space.id
    store.spaces.remove(space)
    assert room.home is other or room.home is store.spaces[0]

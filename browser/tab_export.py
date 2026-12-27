# Your Spaces, their folders and tabs as a bookmarks file, the kind every browser reads (Settings → Advanced →
# Export): a folder for Favorites, then one for each Space, its folders inside and its Today tabs in one of their own.

import html

from .models import Folder

OPENS_ANYWHERE = ("http://", "https://", "file://", "ftp://")


def bookmarks_html(store) -> tuple[str, int]:
    """(the file, how many tabs are in it). Notes, easels and other pages of Eclipse's own aren't: nothing else opens
    them."""
    lines = ["<!DOCTYPE NETSCAPE-Bookmark-file-1>", '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
             "<TITLE>Bookmarks</TITLE>", "<H1>Bookmarks</H1>", "<DL><p>"]
    count = 0

    def write(nodes, depth):
        nonlocal count
        pad = "    " * depth
        for node in nodes:
            if isinstance(node, Folder):
                folder(node.name, node.children, depth)
                continue
            url = node.home_url or node.url
            if not url.startswith(OPENS_ANYWHERE):
                continue
            count += 1
            lines.append(f'{pad}<DT><A HREF="{html.escape(url)}">{html.escape(node.label or url)}</A>')

    def folder(name, nodes, depth):
        pad = "    " * depth
        lines.append(f"{pad}<DT><H3>{html.escape(name)}</H3>")
        lines.append(f"{pad}<DL><p>")
        write(nodes, depth + 1)
        lines.append(f"{pad}</DL><p>")
    if store.favorites:
        folder("Favorites", store.favorites, 1)
    for space in store.everywhere:
        folder(space.name, [*space.pinned, *([Folder("Today", list(space.today))] if space.today else [])], 1)
    lines.append("</DL><p>")
    return "\n".join(lines) + "\n", count

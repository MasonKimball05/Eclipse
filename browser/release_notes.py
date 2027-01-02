# Release notes in full, by the part of the app each is about: What's New (whats_new.py) is the glance after an update,
# this is where its All the Details… button goes (and Help → Release Notes, and ⌘T). On the left the parts that
# changed, with a dot till you've looked at each; on the right what's new, changed and fixed in the one you pick.
#
# Adding a note is one line in NOTES, under the version and the part it's about:
#
#     # 26.1.9.0                    the version, newest first
#     ## Sidebar                    a part, one of AREAS (tests/test_release_notes.py says if it isn't)
#     + Something new.              + new, ~ changed, ! fixed
#     ! Something fixed. A long one
#       carries on, indented.
#     + [mine] About the maker's own apps: only on the maker's copy.
#
# `**bold**`, `*italics*` and `code` work in them. The order they're written in is the order they show in.

from PyQt6.QtCore import QObject, Qt
from PyQt6.QtWidgets import (QDialogButtonBox, QHBoxLayout, QListWidget, QListWidgetItem, QTextBrowser, QVBoxLayout,
                             QWidget)

from . import brand, native
from .feedback import version as app_version
from .motion import FadesIn
from .shortcuts import for_here
from .theme import quiet_scrollbars, stylesheet

MINE = "[mine]"
SEEN = "release_notes_seen"  # {"version": the notes', "areas": the parts looked at}
RUNNING, BEFORE = "version_running", "version_before"  # (which version this is, and the one it was updated from)

# The parts: (name, its icon as SF Symbols has it, the page of Settings that's about it, if one is)
AREAS = [
    ("Sidebar", "sidebar.left", "general"),
    ("Tabs", "square.on.square", "tabs"),
    ("Start Page", "house", "tabs"),
    ("Search", "magnifyingglass", ""),
    ("Constellations", "star", ""),
    ("Ask About This Page", "sparkles", ""),
    ("Passkeys", "person.badge.key", "passwords"),
    ("Ad Blocking", "shield", "privacy"),
    ("Downloads", "arrow.down.circle", "downloads"),
    ("Importing", "square.and.arrow.down", "general"),
    ("Updates", "arrow.triangle.2.circlepath", "general"),
    ("Windows", "pc", ""),
    ("General", "gearshape", "general"),
]
KINDS = {"+": ("new", "New"), "~": ("changed", "Changed"), "!": ("fixed", "Fixed")}

NOTES = """
# 27.1.1.0
## Constellations
+ *Ask Claude* can read your draft and the documents you've attached (PDF, Word, PowerPoint, text), so it can say whether
  your work meets the rubric. Each has a switch there, and is off until you switch it on.
+ *Check my draft* goes through what's asked, point by point: what's there, what's missing, and which claims have no source.
! A photo of a book's page that was saved on its side or upside down has its lines in the right order.
! A slide with a very long title kept no room for its picture, and PowerPoint could say the file was damaged.

## General
! *Site Settings* opens under its button in the top bar and in Little windows, not under the middle of the address, and the
  button stays while it's open.

# 27.1.0.0
## Constellations
+ **Presentations**: a new kind of Constellation, with slides. Paste an outline and each part of it becomes a slide, have
  Claude write them, or make them one by one. A paper can be made one, and back, from its •••.
+ *Present* shows the slides full screen; with a second screen, your notes, the next slide and a clock are on this one.
  *Rehearse* is those in a window.
+ Slides can be saved as **PowerPoint**, with words you can still change and your notes, or as a PDF. The sources they cite
  go on a slide at the end.
+ **Attach documents** to a Constellation of any kind: the assignment sheet, a rubric, slides, notes, or the paper itself in
  Word. They're under Documents on its page. Attach them there, or drag them onto the page.
+ A **Google Doc, Sheet or Slides** open in a Constellation can be attached too: *Attach This Doc*, under its name in the
  sidebar. It stays in Google, and Eclipse keeps its link.
~ The *Star Map* can be opened at any time, before there are any sources too.
+ **Draft has formatting**: font, size, alignment, spacing, indents and lists. With words selected it's for those, and otherwise
  for the whole paper. *Copy Paper* copies it as it looks, to paste in Word or Google Docs.
+ A draft can be saved as a **Word** file: Save, above it. It opens in Google Docs too, and keeps everything where
  pasting may lose an indent.
+ Slides have formatting: a font for all of them, and each one's sizes, bold and italic words, alignment, spacing and bullets. *Use
  on Every Slide* gives the rest one's look.
+ *Save for Google Slides…* and *Save for Google Docs…* save the file, then open Google's page to put it in.
+ **Heading…,** above a draft, puts your name, instructor, course and the date at the top as MLA has them, or on a title page as APA
  does. Saved as Word, its pages are numbered too.
+ **Printed books** can be quoted: *Add a Quotation…*, under one, takes the words and their page. On a Mac, *Read a Photo of the
  Page…* types them for you, and nothing leaves your computer.
+ *Find a Book…* has a button of its own, asks which edition you have, and on a Mac reads a photo of the barcode.
+ Under a book's •••: cite a chapter by someone else, or find the book in a library near you.
~ Draft's page shows a paper's real spacing, and where its style puts the title.
~ Draft's page to write on lines up with the rest of the Constellation's page.
+ An attached assignment sheet can fill in the citation style, how many sources and when it's due: Use as the Assignment…, in
  its •••.
## General
+ **The Privacy Report shows what each site asked for**: your location, camera, password and the rest, and whether it got
  it, beside what Eclipse blocked, cleaned up and turned down there. Pick a site on the left.
+ Eclipse asks sites not to sell or share your data, with the signal some US states make them honor (Global Privacy
  Control). Settings → Privacy turns it off.
+ Email links can open in Gmail: Settings → General → Email links open in.
+ A page can keep the screen on while you're looking at it, as a recipe or a workout timer asks to. Settings → Privacy
  turns it off.
+ Sync can go through a folder you choose instead of iCloud Drive, such as another cloud drive's: Settings → General.
+ Sync can reach a computer with no iCloud Drive: this one carries the changes there and back over SSH. Settings →
  General → Carry it to another computer.
! A screenshot of a whole page could lose a section's heading, on sites where headings stick to the top as you scroll.
! **New since you were here** no longer tints the titles of YouTube's suggested videos, or other sites' lists of related
  pages.
! Going to the next new part of a page could leave a title that's cut short scrolled out of its place.
! Closing a window or quitting could crash Eclipse, if something in the background was finishing at that moment.
+ [mine] **Open Repo in Umbra**: a terminal in a repo you've cloned, from its tab's menu, its page's or ⌘T. A code
  Constellation has it for its own repo.
+ [mine] When a server of yours isn't running, its page says which folder it last ran from, and opens a terminal there
  in Umbra.
~ [mine] Open Repo in Loom is **Open Repo in Perihelion**, the app's new name, once that's installed.
+ [mine] A Space can have an **Umbra workspace**: choose it in the Space's own menu, then open it from there or ⌘T.
+ [mine] **Send to Umbra**: right-click a command you've selected on a page. Umbra shows it, and runs nothing till you
  press Run. **Clone in Umbra** does the same for a GitHub repo you don't have yet.
+ [mine] Web apps you have open through Umbra, such as Homebase on another device, are in ⌘T. One you've closed can be
  reopened from there, or from its page.

# 26.1.10.0

## Sidebar
+ **Click the icon of the Space you're in,** at the bottom of the sidebar, for its start page. Click it again to go back to
  your tab.
~ **Your Space's name opens a list of your Spaces** to go between. Right-click it to edit the Space, or choose *Edit* at the
  end of the list.
+ **A house at the top of the sidebar** opens the Space's start page, and a second click goes back to your tab.
+ **An Extensions button at the top of the sidebar:** the puzzle piece has the extensions you've added, and *Browse New
  Extensions* opens the Chrome Web Store. On a narrow sidebar it's in the row's *⋯* menu or
  the address bar instead.
+ Right-click either button to hide it, or use Settings → General.
+ **Give a Space's background a texture:** right-click the Space, choose *Edit Theme…*, then Static, Paper, Linen, Brushed,
  Dots, Grid or Stars. A slider goes from barely there to plain to see.
+ **A Downloads button at the bottom of the sidebar.** A ring round it fills as a file comes in, and a dot stays until you've
  looked. Right-click it to hide it.
+ With the sidebar hidden and the top bar on, that ring shows at the end of the top bar while a file comes in, and for a
  few seconds after. Click it to open Downloads.
! The search panel is as tall as what it finds. With only a little found, the box you type in moved to its middle.
~ Open folders have a little room around them, so two in a row no longer touch.
! A tab held over a closed folder until it opened, then dropped among the folder's tabs, could land under the
  folder instead. It goes in where you let go.
! Swiping between Spaces with the sidebar hidden and out over the page: the page you left no longer shows through the
  sidebar for a moment.
! Going from a Space's start page to one with a tab open, the page no longer goes dark for a moment.
! With the sidebar hidden and out over the page, a link's address, its preview and messages like *Closed 3 tabs* show
  beside it. They were partly under it.
! So do the cards that ask you something: a site wanting your location, a link to another app, signing in.

## Tabs
+ **The card beside a tab has buttons:** pin it, add it to Favorites or put it in a folder, open it in Split View, or ask
  Claude about it. Point at a tab and move across to them. Favorites have a card now too.
! Leaving a Split View for another Space could take you straight back, when the split had tabs from two Spaces.
+ **Double-click a tab to rename it,** right in the sidebar, in a Space or in a Constellation. Return keeps the name and Esc
  doesn't. Leave it blank for the page's own title.
~ Any tab can have a name of yours, not only pinned ones: *Rename…* is in every tab's right-click menu. Unpinning a tab
  leaves a name you gave it as it is.
! *Control-Tab* with many tabs: the cards go onto a second row rather than getting tiny, and their names stay on them.
! Reader follows the window as you make it smaller. It stayed as wide as it was, with the ends of its lines cut off.
! Reader's buttons can be seen after going from a dark Space to a light one. They were white on white.
! A new note shows how to write in one: bold, headings, lists and checklists. Only *Untitled Note* ever showed.
! An easel's toolbar goes onto two or three rows in a narrow page. Its colors and its save button ran off the edge.
! Long names end in "…" in Peek, Reader, the mini player and the Focus card. They stopped partway through a letter.
! **A page in a Peek keeps up with itself.** It could stay as it first appeared, so scrolling, videos and images that came
  later didn't show.
! Peek opens beside the sidebar. The sidebar's tabs could be seen through its card.
! A tab you left before its page had drawn shows its icon in ⌃Tab and in its preview. It was a blank card.
! On Windows, a tab with no picture yet has a tint of your Space's color in Ctrl+Tab. In most colors it was plain white.
! Messages like *Copied link* show over a Peek. They were behind it.
! A message stays up as you switch Spaces. The page you left covered it for a moment.
~ *Control-Tab*'s cards are drawn by macOS's own SwiftUI on a Mac, over the page whatever's on it.
! YouTube's *Watch Later* shows what's in it when you point at it in the sidebar again. YouTube had changed its page.
! **A note open in two tabs could lose what you'd typed in one.** Undoing a Clear, or bringing a note back from the archive,
  goes to the tab it's already open in.
! A Favorite that's in a Split View in one Space can be split in another, and *Split With* offers only this Space's tabs. Both
  could take you to the other Space.
! Closing one side of a Split View leaves you on the other side, and Undo after *Clear* or *Close Tabs* brings Split Views back,
  and names you'd given tabs.
! ⇧⌘T brings a page back where you'd read to.
! **A tab with something typed in it and not sent isn't archived by itself.** Its text went with it.
! Reader shows articles that some sites put in a box named like a menu or an ad. They opened nearly empty.
! An easel scrolls to everything on it. After about seven captures, the next ones couldn't be reached.
! Redo on an easel no longer takes away something you've just drawn.
+ **Find in a Peek**: ⌘F looks in the card's page, and Esc closes the find bar first. It did nothing.

## Constellations
+ **A Constellation keeps a paper together:** its sources, the quotations you take from them, and what the assignment asks
  for, with how far along you are. *File → New Constellation…* starts one. They're in the Library, and ⌘T finds them.
+ **Each one is a place inside a Space:** click it under the Space's name and the sidebar becomes that project's, with its
  own tabs, pinned pages and Split Views. *‹* and the Space's name take you back out, or press ⌃⌘K to go in and out.
+ **Each has a star sign,** one of the sky's real constellations. Point at it to see it drawn star by star, and its name.
  Right-click to choose another, or to move the Constellation to another Space.
+ *New Constellation* in the sidebar starts one, as File → *New Constellation…* does. Right-click it to hide it, or use
  Settings → General.
+ Drag a tab onto a Constellation in the sidebar to move it in. To take one out, drag it onto the way back to your Space.
  *Move into Constellation* in its right-click menu does it too.
+ **Making one takes a name.** Say what it's for, and paste your assignment in if you like: Eclipse reads the citation style,
  how many sources and when it's due from it, on your computer. The rest is under *More Options*.
+ **How It Works** is on a new one's page: find a page, add it, quote from it, put it in your paper. Each is ticked as you do
  it. It goes once you've been through it, and *How It Works*, in its *•••*, brings it back.
+ **Add This Page** is in the sidebar beside whatever you're reading in a Constellation. It keeps the page's title, authors
  and date as the page gives them, and its text. Select some words and it's *Quote Selected Words*. ⌥⌘K works from anywhere.
+ **One box to add with:** paste a link and Eclipse opens the page and reads it, paste a DOI and it's looked up at doi.org, or
  type a topic to search for. *PDF or Book*, beside it, has the other ways.
+ **Write the paper in there.** *Draft* is a page to write on, with your sources and quotations beside it: click one and it's
  cited where you're writing. The list at the end keeps itself, and a new citation style changes every citation in the paper.
  *Copy Paper* is for pasting it into Word or Google Docs.
+ **Check a paper you wrote somewhere else.** Under *Draft*, paste it in to see which sources you never cited, and which
  citations have no source. It's done on your computer.
+ **What's left to find,** from your assignment, like *3 more sources to find, 2 from journals*, with Google Scholar a click away.
  When there's a due date, you're reminded 3 days before, the day before, and on the day.
+ **Find a Book…,** under *PDF or Book*, fills one in from its title, or type the ISBN by its barcode in the box. Open
  Library, a free catalog, is sent only what you type.
+ **A highlight is a quotation too,** when you highlight on a page inside a Constellation.
+ **Constellations for studying:** keep the pages and PDFs for a class, and learn them with *Flashcards*. Write your own, or have
  Claude make some from what you've kept, each with the words it's from. The better you know a card, the longer till
  you see it again. Press the wrong button and *Last Card Again* takes it back. A paper can have them too, from its *•••*.
+ *Show It*, under a quotation, opens where it's from: the page with the words marked, or the PDF at its page.
+ **Finished with one?** *Finished*, in its *•••*, takes it out of the sidebar. It's all still in the Library and ⌘T.
+ **Star Map** shows a Constellation's sources as stars: the nearer two are, the more alike they are, by the words they
  share. Point at one to see its lines light up, and click it to see what it's near and why. *Search for More Like It* looks
  for others on the web. The button is beside *Sources*, and ⌘T finds it.
+ On the map, a star grows with each quotation you take, and a dashed arrow goes from a page to one you opened from it.
+ **Ask Claude about your sources:** *Ask Claude*, beside *Star Map*. It works from that Constellation only: what your sources say,
  where they disagree, what's missing, an outline, or a check of a paragraph you paste in. Each point says its source, and
  the conversation stays with the project.
+ Quotations in its answers are checked against the text Eclipse kept. *Keep* adds the source's own words to your
  list, and one that isn't in the source says so.
+ **Citations in MLA, APA, ACS, AMA or CSE:** copy one, a quotation with its page, or the whole Works Cited or References, for
  Word or Docs. ACS is chemistry's, AMA medicine's and CSE biology's.
+ ACS and AMA number their sources. They start in the order you added them, and *Change Its Number…*, in a source's *•••*, moves
  one to where your paper first cites it.
+ **Notes on a source:** *Add a Note…*, in any source's *•••*, for what you think of it. It's never in your citations.
+ **Say when it's due,** and its page and the sidebar show it, with how many days are left. *Count Down in a Moon*, in its
  page's *•••*, keeps that over your other apps.
+ **Pages you've opened in a Constellation but haven't added** are offered on its page: add one, or all of them.
+ **Find something in a Constellation:** ⌘F on its page, or the box above its list, looks through its sources, quotations,
  notes, molecules and code.
+ What a page doesn't say, such as who wrote it, is marked for you to fill in. Nothing's guessed. A DOI can fill in the rest
  when you press *Look It Up*, which asks doi.org.
+ **A Constellation can be for code:** choose *Code* when you make one. *Find Code* looks on GitHub, in folders you choose on
  this Mac, or on the web. Keep a whole file, or only the lines you need.
+ On any page, select some code, right-click and choose *Keep Code in*. On a file's page on GitHub it keeps the exact lines and
  version, with the license.
+ *Add to Repo* puts it in a Git repo of your own, as a commit that says where it came from. *Files* shows what's in
  there, folder by folder, and its commits. Eclipse never pushes it anywhere or deletes it.
+ Its *Overview* has your project's folder, what isn't committed, and the code you've kept. Have a project by that name already?
  Eclipse finds it in your projects folder and uses it.
+ **Commit your own changes** from there too: *Commit…* lists what's changed, for you to choose from and look over. Files that
  look like they hold keys or passwords start switched off.
+ **Ask Claude about your code:** what a piece does, which of two to use, what could go wrong. It sees what you've kept and
  what's in the repo, and *Keep This Code* keeps what it writes.
+ Code is in color.
+ **A Constellation can be for biochemistry:** choose *Biochemistry* when you make one. It's a paper with *Molecules* too: look
  one up by name in PubChem, draw it, or open a .mol or .sdf file. Each has its formula and weight, and says which links it has:
  peptide, disulfide, glycosidic, phosphodiester and more. Click one to see where.
+ **Molecules in 3D:** press *3D* on one and drag to turn it. Click a bond or an atom to see what it is, how long, and at what
  angles. The shape's an approximate one that Eclipse works out.
+ **Draw a molecule** with every type of bond, from single and double to hydrogen bonds and van der Waals contacts, with its 3D
  model beside it as you go. There are rings to place, and what a click would add shows before you click.
+ Keys for the pen: C, N, O, H, P, S and F, 1 to 3 for bonds, 5 and 6 for rings. Delete takes away what's under the
  pointer. Two fingers move the page and a pinch zooms. Close it by accident and *Reopen* brings your drawing back.
+ *Save Picture…* saves a molecule on white for a paper, flat or in 3D as you've turned it.
+ **Build a chain from its sequence:** *Build a Chain…* makes a peptide, DNA or RNA from its letters, with its bonds, formula
  and weight. DNA and RNA can have both strands, with the hydrogen bonds between them.
+ *Add a Piece…* puts an amino acid, a sugar, a base or a nucleotide in your drawing.
+ Two more contacts to draw: pi stacking and cation–pi, from the middle of a ring.
+ **Write a reaction** as you would on paper: *glucose + ATP -> glucose 6-phosphate + ADP*. Its molecules are looked up and drawn on
  each side of the arrow, with the enzyme over it, and Eclipse says whether the two sides balance and which links change.
+ *Balance It* works out how many of each a reaction takes, and *Save Picture…* saves it for a paper.
+ *Insert…* puts your molecules, small ones like H₂O, or an arrow in a reaction. Close it by accident and *Reopen* brings it back.
+ **A molecule at a pH:** press *At a pH* on one and drag the slider. It's drawn with the charges it mostly has there, with its
  average charge, its pI if it has one, and which groups have lost an H⁺. *Add This Form* keeps it. Reactions can be at a pH too.
+ **R and S, E and Z:** a button on each molecule says how many it has, and shows them on the drawing. One that Eclipse can't
  settle is left without a letter.
+ **Curved arrows:** draw where the electrons go, from a lone pair or a bond, and *Follow the Arrows* draws what comes of it.
  *Next Step…* on its card makes that the next molecule. *Lone Pairs* shows them on any drawing.
+ *Add a Piece…* has the molecules on your page too.
+ *Ask Claude* knows your molecules and reactions too, with the formulas and weights Eclipse worked out.
+ **PDFs can be sources:** *Add a PDF…*, under *PDF or Book*, or right-click one in your downloads. Its text is kept page by page, a quotation knows its
  page, and *Look It Up* fills in the citation. A scan is kept without its text.
+ **Your Constellations on your other computers:** Settings → General → Sync, on each one. Their sources, quotations, texts and
  code go through iCloud Drive. What you've asked Claude stays where you asked it.
+ **Send a Constellation to someone:** *Share…* on its page makes one file of it, with its sources, quotations, texts, molecules,
  reactions and code. Opening the file in Eclipse adds the whole thing as a Constellation of theirs, after asking. Which folder
  your repo is in and what you've asked Claude stay with you, and it asks before sending code from your own files or a repo that
  may be private, or anything from your Excluded Sites.
+ *Open Constellation File…*, in the File menu, opens one you were sent. So does double-clicking it, dropping it on the Dock
  icon, or *Open Constellation* in your downloads.
+ **Save as PDF:** a star map with what each source is near and why, your molecules and reactions, your sources and quotations,
  your code, or all of it. It's under *Share…*, drawn dark on white to print. *Save Picture…* on a molecule or reaction can be a PDF too.
+ Nothing's kept from private windows or your Excluded Sites, clearing your history leaves Constellations alone, and Back Up
  Everything has them.

## Ask About This Page
! Opening it no longer leaves a second set of close, minimize and full screen buttons beside the first, and its title
  isn't cut across by the top bar's shade.
! A file or tab you've added with a long name keeps its ✕, to take it out. The name pushed it off the panel's edge.
! An answer that mentions a tag, such as *section* in angle brackets, is shown whole. It used to stop there, in Ask on Page too.
! You can scroll up to read while an answer is still coming.
! Your question is shown as you typed it, symbols and all, and a file too long to read whole says so.
+ **New conversation** can be undone.

## Start Page
+ Right-click a site in *Most Visited* and choose *Don't Show This Site* to take it off. ⌘-click one, or click it with the
  middle button, to open it in the background.
! In a small window its parts no longer sit on top of each other or run off the side. There's less of it instead.
! A long title ends in "…" rather than partway through a letter, and one with an "&" in it keeps it.
! Sites are named better: *The New York Times*, not *Nytimes*.

## Search
! **Clear History and *Keep Out* leave none of a page's words on your disk.** Some stayed in the search index's file.
! A site kept out from the start, let back in and kept out again went on being searchable.
! *16:9* and *14:30* are searches, and addresses like *президент.рф* open.
! Typing an open tab's words in any order finds the tab, and so does a renamed tab's own title. Only its page in your history
  was offered, which opened a second copy.
~ **⌘T answers more at once:** `20% off $50`, `12 x 12`, `6'2" in cm`, `1 1/2 cups in ml`, areas, pressure and energy, and a time
  somewhere else (`3pm est in london`).
+ Type or paste a paper's DOI (`10.1038/…`) to open the paper. A link pasted inside quotation marks or `<…>` opens too.
! `node.js` and `index.html` are searches in Little windows and private windows too.

## Downloads
+ **PDFs open in a tab,** with their pages, zoom, search and printing, rather than being downloaded. Ask Claude about one, add it
  to a Constellation, or right-click its tab for *Mark Up PDF*. Settings → Downloads has *Open PDFs in a tab* to turn it off.
! Closing a tab before its download had finished could make Eclipse quit, with Claude naming your files.
+ How long a download has left. Once it's done, its size.
+ *Try Again* beside a download that failed or that you canceled, and a button that opens your Downloads folder.
! On a Mac, a download that had just finished was listed twice, the second time under *Earlier*.
! On Windows, a failed download is in red, and a search that finds nothing says so.
! Eclipse's Dock icon bounces once when a download finishes while you're in another app. It went on till you came back.
! A private window's download asks and says things in that window. They were in the main one.
! An older copy you've since changed is no longer called the same file as a new download, with the new one offered to the
  Trash.
! Canceling a video download takes its picture and half-finished file with it.
! Download Video notices *yt-dlp* once you've installed it. It took a restart.
+ **Undo a new name** *Tidy Downloads* gives a file. Names like “Report v1.25” keep their number.
! **Downloading a video** as MP4 at 1440p or 4K gave you 1080p.

## Windows
+ **Countdown Moon:** the days till a trip, an exam or anything else. Choose it in *New Moon…*, or type *countdown Trip Jan 15* in ⌘T.
  *Tell Me the Day Before, and on the Day* is in its menu.
+ **Pick It Again:** when a site changes and a Moon loses its piece, click where the piece is now. The Moon keeps its name,
  place, size, group and what it tells you. The button is on the Moon, and *Pick It Again…* is in every page Moon's menu.
+ **Remember Its Number,** in a Moon's menu: its price or score is drawn as a line along the foot, with its lowest and
  highest. Point at the line to see when. *Tell Me When* then has *Its Number Is the Lowest Yet*, and the highest. Only the
  Moons you ask remember, and the numbers stay on this computer.
+ **Keep Moons to yourself:** Settings → Moons → *Leave Moons out* keeps them out of a shared screen, recordings and
  screenshots, your own too. On a Mac.
+ **Moons on your other computers:** turn on *Sync your Moons too* under Sync in Settings → General, on each one. A Moon from
  another computer waits on the start page till you bring it out.
+ **Moons from scripts and Shortcuts:** `tell application "Eclipse" to update moon "Render" to "40%"` makes a Moon, and says
  something else in it each time after. A percentage is a bar too.
+ **The button you'd want is on the Moon:** pause a timer, reload a page, check a number now, write in a note. It's beside *•••*.
+ **Keys for the Moon you clicked:** Space for that button, arrows to move it, + and − for its size, Return to open it, and
  Delete to remove it, which can be undone.
+ *Change How Long…* sets a timer again, and *5 More Minutes* is on the message when one's up. A note can be copied whole, or
  opened as a full note.
! A Moon of a page whose address has a # in it reloads properly. It stayed as it was.
! Hidden Moons don't overlap on the start page in a narrow window: the ones there's no room for are under *More*.
~ When a timer Moon is up and you're in another app, Eclipse's Dock icon bounces once. A see-through one turns solid till
  you've pointed at it.
! A Moon told to watch for a price below yours notices a sale when *Shipping* or *Delivery* is on the next line, and reads
  1.199 as 1,199 for a price in €.
! A Moon sees scores like 98:95 change. It took them for a time of day.
! Moons are up to date when you open the lid. They didn't count the time your computer was asleep.
! A hidden Moon's card no longer says to double-click it: a click brings it out.
! A Clock Moon says *5 hr 45 min ahead*, not *5.75 hours*.
! *New Moon…* stays on the screen when it asks you something, and its pictures look like the Moons you get.
! A message too long for a small Moon is written smaller, and pointing at it shows all of it.
! The buttons along the top of a Moon with no page in it don't cut through its title. They were drawn over it.
+ **A new private window says what private means:** what's forgotten, what's kept, and who can still see what you do. It
  was blank.
! Resizing a Moon is steady. Its size and picture jumped about while its page caught up with you.
! After moving to a much bigger or smaller screen, the window keeps its size, as far as there's room, instead of opening as small as it goes.
! **Videos in a private window go full screen.** The button did nothing.
! Closing the window while a video fills the screen no longer leaves the page stuck in full screen.
! A Moon a script writes stays gone once you remove it, after you reopen Eclipse too.

## General
! **Sync is safer when something goes wrong.** If your tabs file is damaged, your disk is full, or Eclipse closes unexpectedly,
  your other computers' newer Spaces are no longer deleted or replaced by older ones.
! When a Space is deleted on another computer, tabs only this one had go to the Archive. They used to close for good.
~ Sync no longer sends the names and locations of pinned files, notes and other pages that only open on this computer.
! Notes keep what you typed: `<b>` or anything else like HTML in one took everything after it along when you opened it again.
  Empty lines, indented lines, and `~~` or `_` typed as they are come back too.
! Highlighting across a page's own hidden styles or scripts no longer changes how the page looks, and is found again.
! Zap remembers what you hid on sites built with names like `w-1/2`, and works where that site's Boost is off.
! Changing a password on a site offers to update the login it's for. It used to save a second one with no name.
! Importing passwords again never puts an older one back over one you've changed since.
! A Bitwarden login with several websites is imported for each of them, and Eclipse says how many were left out.
! Filling in an address leaves a card's fields alone. Your phone number could go in the card number.
! Your password goes in a page's sign-in form, not the sign-up above it.
! Eclipse offers to save a new card after the page moves on from a payment.
! Watch This Page tells you about new version numbers, and no longer takes a sign-in page or an empty one for a change.
! A site's question about your location, camera or notifications goes away when you leave that site.
! Calendar folders show an event's own name, not its reminder's, leave out events that were called off, and carry on past a
  date they can't read.
! Importing from Arc brings the tabs of split views, and every profile's Favorites.
! Userscripts with names in other alphabets no longer replace each other, and ones with a `GM` or `unsafeWindow` of their own
  run.
! An extension or userscript you remove while it's updating stays removed, and one updated while it's off starts when you turn
  it on.
! Extensions can take as long as they need to answer, such as while you unlock a password manager. Alarms set weeks ahead no
  longer go off at once.
! A backup restored on one computer stays restored, even if another's clock is ahead. A restore that's interrupted finishes
  the next time Eclipse opens.
! *Back Up* tells you if your latest tabs couldn't be saved. It used to say it had worked.
! Restoring a backup counts every extension and userscript in it before asking you, however its files are named.
! A site's question, such as for your location, goes away with its page when you open the start page or a Space with no tab
  open. It's back when you return to the page.
! In a light Space, Settings no longer has a dark square behind the shield at its top, or a white strip under its sidebar.
+ **A page that won't load says why,** in your Space's colors, with *Try Again*. A mistyped address offers a web search.
  When you're offline, the page loads by itself once you're back.
! On Windows, *Share…* copies a page's link or starts an email with it. It only said sharing isn't available.
! Find on Page no longer covers a site's *Allow* and *Don't Allow* buttons, or its notifications. They move below it.
~ Panels fade away as gently as they appear: ⌘T, a site's questions, notifications, Reader, and the Focus and Now Playing
  cards. When one notification goes, the rest glide into place.
+ **Low Memory Mode,** in Settings → Tabs: tabs sleep after 5 minutes, and only a few stay awake behind the one you're on.
  Tabs playing sound, on a call, or with something half typed in them stay awake as always.
+ *Limit animations to 60 frames a second*, in Settings → General, for screens that show more.
! On a Mac, closing a tab, putting it to sleep or going to another site gives back all its memory. A picture of the page
  you left used to stay behind.
! A tab left open all day no longer holds on to a little memory for every page it went to
~ In ⌘T, the command you've named comes before others with that word in them: *settings* lists Settings, then Site Settings.
~ *Settings → Extensions → Add Extension* opens the Chrome Web Store, where each extension's page has an *Add to Eclipse*
  button. You used to have to paste a link. *From a Store Link…* still takes one.
~ *Add to Eclipse* is where the store's own *Add to Chrome* button was, and the store no longer says an extension is
  unavailable when Eclipse can add it. It says *Downloading…* while it works, then *Downloaded*: click that to check for
  updates or uninstall.
~ The window that asks before adding an extension has its icon, and says what it can do in plain words. The technical names
  are under *Details*.
+ **VPN extensions work, like Proton VPN's.** Press Connect and Eclipse asks to restart, then comes back
  with it on: pages, private windows and video downloads all go through it, and if it drops, pages stop loading instead of
  going around it. Video calls may be worse, or not connect, while it's on. Turn it off and restart to have them back as
  they were.
! An extension's window no longer sits on its loading screen for good when it looks for a file it doesn't have.
! Extensions reach every site they're allowed to. Some couldn't, and signing in to Proton VPN's ended in *Failed to
  fetch*.
! On Windows, an empty section of the Library keeps its title and search box at the top. They were halfway down.
~ On a Mac, ⌘T is drawn by SwiftUI, and its box is macOS's own. It looks and works as it did.
~ Welcome to Eclipse is drawn by SwiftUI on a Mac too, with a small picture of the window for each thing it shows you.
+ **Eclipse keeps a copy of your Spaces, tabs and settings before it moves to a new version.** *Show Copies from Before
  Updates* in ⌘T opens the folder they're in.
~ **A newer web engine,** with security fixes up to Chromium 158. On a Mac it needs macOS 14.4 or later.
! *Block Ads & Trackers* has its "&" back in the View menu. On Windows, *Look Up in Dictionary*, which did nothing there, is
  gone from the menu for selected text.
! Script Editor, Shortcuts and other apps can use Eclipse's AppleScript words. macOS wasn't reading them.
! On your card in Settings, the link beside *Started with Eclipse* says which year's eclipse it opens. It showed the day you
  started.
! The cards that ask you something (a site that wants your camera, or to open another app) fit any page, with the site's
  whole name shown. Before, a long name or a button could be cut off.
! A notice with *Undo* fits a small window. *Undo* was off its edge, and couldn't be pressed.
! In a narrow page, like one in Split View, the cards for a page that stopped or isn't secure fit it.
~ Find says *No matches* when a word isn't on the page. It said 0/0.
! On Windows, the *New Live Folder*, *Space Rules* and *Boost* forms fit the screen and can be read in light mode. New Live
  Folder has a menu for what to follow, and shows only what that needs.
~ Adding an extension or a userscript, the *Privacy Report* and *Send Feedback* are Mac windows now, in light and
  dark, as Settings and Downloads are.
! On Windows, the chosen row in the Library can be read: its icon was the same color as the row. The search box no longer
  moves up and down as you go between sections.
! A slider's knob has an edge you can see in a light Space. It was white on white.
~ *Import from Arc* is only offered on a Mac, where Eclipse can find Arc's data.
+ **Using the keyboard, you can see where you are.** Going from one button, switch or menu to the next with Tab puts a ring
  round it, in Eclipse's forms and pages, and scrolls to it if it's out of view.
! *Privacy Report* and *Send Feedback* don't open a second window if one is open. What you were typing is still there.
! On Windows, Settings no longer says that showing passwords and filling cards asks for Touch ID. Nothing was asked.
! On Windows, Settings and Eclipse's other windows can't be made so small that parts of them are cut off, and *Ctrl+W*
  closes them. So does *Esc*, except where it could lose what you've written.
! *Try Again* on a page that still can't be reached doesn't flash another error page on a busy computer.
! VoiceOver finds the sidebar's tabs, pinned tabs, folders and Constellations. Before, none of them were there for it.
! VoiceOver says what each button and field in Settings and Downloads is for, not what its picture shows.
+ Screen readers say what each switch and menu in Settings is for on Windows, not only that it's one.
+ **Sites that ask for a name and password before they show anything,** like a router's page, can be signed in to. They only
  said you weren't allowed in. A password you've saved can be used.
+ Websites that work on your own files can save to them, once you say so. It was always refused.
+ **More on hover.** Back and Forward name the page they go to, a closed folder names the tabs in it, History and Downloads
  give the exact day and time, and a button that's gray says why. A name that's cut short is whole.
+ **Undo** for a highlight, a saved prompt or a site in the web panel you've removed. A page you watch asks before it stops.
! A site in the web panel is kept if you quit while it's still loading.
! Something damaged in your saved session can't stop Eclipse opening. Only that piece is left out, and the file as it was is
  kept beside it.
+ The address says so when a page isn't encrypted, or its certificate has a problem and you chose to visit it anyway.
! Tooltips have the shortcuts you've set in Settings. They always had Eclipse's own.
! Tooltips have your Space's colors, and long ones aren't squeezed into a narrow column.
! A page that isn't there, or that you're not allowed to see, says so in plain words when the site itself says nothing.
~ *Increase Contrast*, in your computer's settings, is followed: clearer edges, and no faint text. *Reduce Motion* takes effect
  at once, without opening Eclipse again.
! If a save fails, on a full disk say, Eclipse tries again as you quit. Changes from the last few seconds could be lost.
! **With a VPN extension on, uploads over 1 MB to *http* sites go through.** They waited a minute, then failed.
! **An extension's pop-up grows to fit** when its content comes late, as after signing in. It was left the size of its loading
  screen. Clicking its icon again puts it away.
! A pinned extension's icon takes your click even while the number on it is changing.
! Extensions added from a file, with names in another alphabet, no longer replace each other. An update that can't be copied
  leaves the one you have.
! A profile's name can be in any alphabet, and Settings → Profiles lists ones no Space uses, so you can clear their sign-ins.
! A Live Folder takes an address without its *https://*, and *feed:* and *webcal:* links.
! **Calendar Live Folders show events that repeat monthly or yearly.** They were left out once their first date had passed.
  Weekday-only events keep off weekends.
! Live Folder titles no longer show codes such as *&#8217;*, and one bad link in a feed doesn't stop the rest.
! *Mark Up PDF* names its copy after the PDF, even if the tab has gone on to another page.
~ Links you open or copy lose more tracking tags: Amazon's outside the US, and Facebook's, TikTok's, YouTube's and the New York
  Times' share tags.
+ **Links in a Note open:** ⌘-click one, or right-click it. What you paste from a page takes the Note's own look, where it was
  black on white in the page's font.
+ **Undo a Zap** from the message that says it's hidden. Clicking an empty part of the page no longer hides the whole page.
! Your highlights show on pages whose words come after they load, and on sites that change page without loading one. Picking
  one in ⌘T scrolls to it.
+ Taking a page off **Read Later** has an Undo, its saved text included. Undo after saving one again no longer takes it off.
~ A page **Space Rules** blocks has *Open Anyway* on it, not only in a message that fades, and it lets in the whole site.
! A Space's schedule from one time to the same time is the whole day. It never came on.
+ **Backups** include the numbers your Moons have remembered.
+ The **Library** finds every word you type, in any order, and looks in what notes and *Browse for Me* answers say.
~ *Stop Watching for Changes* says so, with an Undo. *Open Anyway* in a focus session lets in the whole site.
~ **Reader** keeps your place, and a translation, when you change the text size or theme. Arabic and Hebrew read from the right, and Chinese and Japanese articles say how long they really take.
~ **Filling in an address** chooses your state and country in menus however they're written: “TX” finds “Texas”, and “USA” finds “United States of America”.
~ **Several pictures dropped on an Easel** land side by side, not all on one spot.
! **A calendar's Live Folder** dropped an event of several days after its first. It stays till it's over, and says its dates.
! **History** missed every page a site shows without loading a new one: a video opened from YouTube’s front page, a file on GitHub. They’re kept now, in *Pages you’ve read* too. So is what you read in a Little window or a Peek.
! **Find** (⌘F) looks again once a page has finished loading, instead of staying on “No matches”, and drops its count when you go to another page.
! **Translate** works on the next page of a site that shows it without loading one. It said “Showing the original”, and could put the last page’s words there.

# 26.1.9.4

## Ad Blocking
! When YouTube won't play a video because of ad blocking, the player says so. It was left black, with nothing to say why.
! Turning ad blocking on or off reloads the page you're on, and YouTube, so it takes effect right away.

# 26.1.9.3

## General
+ Every day of the year has had a solar eclipse. On your card in Settings, the day you started with Eclipse links to the
  one that fell on it, and says where it was seen.
+ **New since you were here:** go back to a thread or a changelog, and what was added since your last visit is tinted.
  Click *3 new* by the address to go through it; right-click it to hide it, or turn it off for a site. Settings → Privacy
  turns it off everywhere. Eclipse keeps no text for it.
! A blocked ad no longer leaves a blank space on YouTube's home page: the videos close up around it. Other sites' empty ad
  boxes go too, with the *Advertisement* over them.
~ A page's right-click menu looks like Eclipse's others: its icons, its words, a touch of your Space's color, and what
  you clicked on first. *Open Link in Little Window* is new in it.
~ *Open Link in New Tab* opens it behind the page you're on, and says so at the top right: click that to go to it. Back,
  from the start of that tab, closes it and returns you to the page you came from. In private windows too.
! *Open Link in New Tab* always opens a tab. From a pinned tab or a Favorite, it came up in a card over the page.
! A quick right click on a link no longer opens a menu that's gone at once.
! A site you add to Settings → Privacy → *Excluded Sites* always shows up in the list at once. Now and then it didn't.

## Sidebar
! Opening the sidebar with its button or ⌘S is smooth: it slides in all of one piece, pushing the page along. Its tabs
  used to appear at once over the page, with the rest of it catching up underneath.
~ With the sidebar closed, the top bar no longer keeps a place for it: the page's part goes all the way across, and the
  buttons and address move over.

## Start Page
+ **Where Was I?** Come back to a Space after a day or more, and its start page lists the pages you were in the middle of.
  *Sum It Up* has Claude remind you what you were doing. It's in ⌘T any time.

## Windows
+ **Moons:** pull a piece off a page (a score, a build's status, a price) and it floats over your other apps, still live.
  Right-click the page and choose *Make a Moon…* (it's in ⌘T and the View menu too), then click a piece to see it as a Moon. *Smaller* and *Bigger* change how much of the page it takes, and *Make Moon* (or a second click) makes it.
+ **New Moon…** in the View menu shows every kind there is, with a picture of each: a piece of the page you're on, or a timer,
  weather, clock, note, your downloads, the next eclipse and more. Type *moon* in ⌘T for it too.
+ A Moon can tell you when it changes: a new score, a build that's done. Turn it on in its menu, and it gets a ring and a
  line saying what changed. Hidden Moons tell you too.
+ For a piece of a page, say what counts. *Tell Me When* in its menu has *It Says…* ("In Stock"), *It Stops Saying…*, and
  *A Number Goes Below…* or *Above…*, for a price or a score.
+ Every Moon gets the name of a real one in our solar system, from Luna to Dysnomia. No name comes up again until all 209
  have been used.
+ A Moon isn't a tab: it stays out of the sidebar and your history. Drag it anywhere (it lines up with the screen's edges
  and other Moons), resize it by a corner, an edge or a pinch, double-click it to open its page. Moons come back when
  Eclipse opens again: each shows how it last looked, and their pages load one at a time.
+ Moons with no page in them, for next to no memory: a **note** is a few lines you write right in it (double-click
  it, or type *note buy milk* in ⌘T), and a **Downloads Moon** shows what's downloading and how far it is.
+ [mine] A **Next Event Moon** shows what's on now and next today, from Daybook. Double-click it to join once it's near,
  and it can tell you ten minutes before.
+ A Moon can belong to one Space. *Show In* in its ••• menu has it come and go with that Space, or stay in every one.
! The three dots on ••• buttons are all the same size.
! A window closed while it was still fading could, rarely, crash Eclipse.
! A Little window kept on top stays there when you switch to another app.
+ Choose what a Moon stays on top of, with *Keep on Top* in its ••• menu: every app, just Eclipse, or nothing.
+ **Groups of Moons:** *Group With* in a Moon's ••• menu puts Moons together. Drag one and the others go along; hide one, or
  bring it back, and they all do.
+ **See-through Moons:** faded while you work, so you can see what's behind them, and solid when you point at them or they
  have something to tell you. *See-Through Until You Point at It* is in the ••• menu.
+ **Settings → Moons** lists every Moon you have, in whichever Space, to hide, show, rename or remove. It also has what a new
  Moon stays on top of, whether it's see-through, and whether Moons rest.
+ Hide a Moon with its – and it waits on the start page, with a picture of how it looked. Click it there to bring it back.
  ⇧⌘M hides or shows them all.
+ Rename a Moon from its ••• menu: *Pasta* for a timer, say, and that's what it says when it's up.
+ The menu also has its size, how often it reloads, *Let Me Click in It* and *Play Its Sound*. Remove one by
  mistake and *Undo* brings it back.
+ A Moon that isn't changing rests: it shows its picture and uses almost no memory until it's due to reload. *Always Keep It
  Live* in its menu stops that.
+ **Moons with no page in them:** a service's status page, GitHub checks, the weather, a timer or a clock, drawn by Eclipse
  itself. A dozen take less memory than one tab, so they're always live. Type *timer 10*, *weather Boston* or *clock Tokyo*
  in ⌘T.
+ **The Eclipse Moon** counts down to the next solar eclipse, says where it'll be seen, and shows the Moon creeping over the
  Sun as the day gets closer. Type *eclipse* in ⌘T. It can tell you the day before, and as it happens.
  The start page offers you one, once.
+ On a status page, or a GitHub repo or pull request, ⌘T and the right-click menu offer one of these. A Moon you already
  made from a status page has *Use the Lighter Version* in its menu. (GitHub needs its command line tool, gh. Weather looks
  up the place you type with Open-Meteo.)
! The mini player no longer disappears while you're in another app.
! YouTube's ads no longer show as what's playing, in the sidebar's card or in other apps that ask Eclipse.
+ Scripts can set a video's speed and captions, like it, read its chapters and put it in the mini player: see *media* in
  Eclipse's AppleScript dictionary.
+ Little windows suggest addresses as you type: sites you use are filled in, and pages from your history are listed.

## Ask About This Page
+ Ask a follow-up in a Little window: the conversation stays until you go to another page.

# 26.1.9.2

## Sidebar
~ The hidden sidebar sits closer to the window's edge when it's out, with the same space on both sides inside it.
+ *New Space* has everything a Space can: up to three colors, light or dark, an icon, a profile and its start page. The
  window shows the colors as you pick them.
~ The *Toggle Sidebar* button has a rounder icon, like the ones beside it.

## Start Page
~ The start page is on in every Space unless you turn it off there: right-click the Space's name. The switch in Settings
  now sets every Space at once. If you'd turned it off for all of them, it's back: turn it off again there.
! With the sidebar hidden, the start page is in the middle of the room beside it. It was up against it.

## Importing
! Importing from Arc again no longer adds a second copy of a Favorite you'd gone on to another page in. Neither does
  *Keep Both* when you turn on sync.

## Windows
+ Little windows show the page's title beside the site. Point at the address for the whole of it, *Site Settings* and
  *Copy Link*.
+ Choose where a Little window's page goes: the arrow beside *Open* lists your Spaces and Split View.
+ Find (⌘F) works in Little windows.
+ The pin in a Little window keeps it on top of your other apps.
+ Reader View, *Listen to This Page* and *Ask About This Page* work in Little windows, from the three dots or their keys.
+ Links from other apps can open in the Little window you already have, instead of one each: *Settings → General*.
+ A site's links can always open as a tab: the three dots in its Little window. *Site Settings* turns it off again.
~ Little windows open wider, where you last left one, and at the size you gave that site's. A sign-in popup gets the size it asked for.
~ Little windows have a Forward button, a loading bar in your Space's color, and slimmer edges.
! A download started in a Little window is mentioned there. It was said in the main window, behind it.
! A Little window's words follow when your Space changes color, or between light and dark.

## General
~ With the top bar on, the hidden sidebar comes out as one card, up to the top of the window: behind the window's
  buttons and your Space's name, with the page's shade going on behind it.
! The top bar's shade stays off the page when no tab is open.
! The window's buttons are level with the rest of the top bar.
! The plain address in the top bar shows its icon again, with the red warning for a site whose certificate isn't right.
! The app icon you picked stays in the Dock while Eclipse is closed or updating. It went back to the gold one.

# 26.1.9.1

## General
~ The top bar shows where the sidebar ends: the part over the page is a shade of its own, joined to the page, with Back,
  Forward, Reload and the address in it. It stays put while the hidden sidebar slides in and out.
~ Buttons and menus in Settings are easier to see in dark mode.
! *Classic Settings…* has a bar of its own at the bottom of Settings. It was drawn over the last page's name.
! The top bar's Add button can be read in light mode when your Mac is in dark mode.
! Payment Cards has its icon in Settings.

# 26.1.9.0

## Sidebar
+ Your Space's name sits at the top, beside the window's buttons. Click it to edit the Space or, with more than one
  profile, to go to another. Settings → General can put it back over the tabs.
+ Drag the sidebar out to 500 points, from 420. More Spaces, Favorites and buttons show as there's room.
+ The hidden sidebar can be resized while it's out over the page: drag its edge, or double-click it to reset.
+ When it's narrow, what there's no room for at the top is in a ⋯: Forward, Reload and Hide Sidebar.
+ A pill points to the tab you're on when it has scrolled out of sight. Click it to go there, and again to go back.
+ *Tab size* in Settings sets the size of tab titles in pixels, from 10 to 20. Rows and icons follow. 13 is the
  default, and 15 is close to Arc's.
~ Archived Tabs and Downloads moved from the bottom of the sidebar into the search button there, so at least three
  Spaces show. Right-click the button for the archive's menu.
~ Favorites are rounder and bigger, three to a line, and the one you're on has a ring in its site's own colors.
~ An open folder is one card around its tabs.
! A tab held over where it already is lights up there. The sidebar used to make room for it beside itself, as if it
  would move.
! The top row lines up with the window's buttons every time. It could sit a few points above them.

## Tabs
+ *Mute This Site*: right-click a tab that's playing, or turn off Sound in Site Settings. The site stays quiet in every
  tab until you unmute it.
+ A tab's preview has a play or pause button when the tab has something playing or paused.
! A link flicked quickly on a busy page no longer sticks to the pointer and holds the window until you click.

## Start Page
+ ⇧⌘H goes to the start page with your tabs left open, and again goes back.
+ Right-click it, or go to Settings → Tabs, to hide its parts: the Space's name, the search box, most visited, recently
  closed.
+ It offers to make Eclipse your default browser, until it is or you close the offer.

## Search
+ The magnifying glass at the bottom of the sidebar (⇧⌘F) lists the tabs you used and closed last. Type to look through
  every Space's tabs and your history.

## Ask About This Page
+ *+ Add tabs or files* brings other tabs and files into the conversation, Word, Excel and PowerPoint files too.
+ Type a follow-up while it's still answering and it's asked next. ■ stops an answer.
+ Ask out loud with the microphone.
+ Keep questions you ask often in the ⚡ menu, or type / and the question's name.
+ Schedule a question to be asked about a page every day, with each answer sent to you.

## Passkeys
~ The card offering your saved accounts is small, in the page's corner, and shows the one you used last first. Saved
  cards and addresses are offered the same way. Drag it wherever you like, and the next one comes up there.
! It no longer comes up for sign-up and newsletter boxes. Its × keeps it away in that tab until you click the field.
+ Sync your passkeys between your computers: with Sync on and a recovery PIN set, turn it on in Settings → Passwords &
  Passkeys on each one. They're locked with your PIN before they leave.
+ They work in sign-in forms embedded in a page, on a company's other domains, and with sites that lock your data with
  a passkey.

## Ad Blocking
! YouTube's checks for an ad blocker no longer find one, so its "ad blockers aren't allowed" message shows less often.

## Importing
+ Settings → General → Import… shows the browsers on your computer. Pick one, then choose what comes with you.
+ Firefox, Zen, Dia, Opera and more join Arc, Chrome and Safari. Any other browser can come from its exported bookmarks
  file.

## Updates
+ *Install When I Quit* downloads an update while you browse, and installs it when you quit. Settings → Advanced can
  do that for every new version. (On a Mac.)
+ Pause or cancel an update's download, and see its speed, how long is left, and why it's slow or stopped.
+ These release notes, by the part of Eclipse each is about.
! A download that stalls reconnects and carries on from where it stopped.

## Windows
+ Passkeys work with Windows Hello.
+ Import finds the browsers on a Windows PC.

## General
+ A bar across the top, as Dia has: the window's buttons and the address in one row, with an Add button, the page's
  title after its site, and every extension's icon. Each is off until you turn it on in Settings → General.
~ Switches and menus in Settings sit in the middle of their rows.
+ Settings → Advanced: ask before quitting or closing the last tab, archive Today's tabs when you quit, choose whether a
  typed question goes to Claude or a search, a sound when an answer is ready, and your tabs as a bookmarks file.
+ A light tap from the trackpad as a tab drops into place, you reach another Space, or a swipe has gone far enough to go
  back. Settings → Advanced turns it off.
~ The top bar's address is plain text, and becomes a box with the whole address when you point at it, with a button for
  Site Settings.
~ Click the top bar's address and it opens right there, with Go, the microphone and *Add tabs or files* under it.
~ A page's loading bar is in your Space's colors. With the top bar on, it runs along the address.
! Your Space's colors fade smoothly. Dark ones showed faint diagonal lines where one shade met the next.
! Rows in Settings no longer show through the page's title as you scroll.
"""


def parse(text: str) -> list[dict]:
    """[{"version", "areas": [{"name", "notes": {"new": […], "changed": […], "fixed": […]}}]}], as they're written."""
    releases, notes = [], None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line:
            notes = None
        elif line.startswith("# "):
            releases.append({"version": line[2:].strip(), "areas": []})
            notes = None
        elif line.startswith("## ") and releases:
            releases[-1]["areas"].append({"name": line[3:].strip(), "notes": {k: [] for k, _ in KINDS.values()}})
            notes = None
        elif line[:2] in ("+ ", "~ ", "! ") and releases and releases[-1]["areas"]:
            notes = releases[-1]["areas"][-1]["notes"][KINDS[line[0]][0]]
            notes.append(line[2:].strip())
        elif line.startswith("  ") and notes:
            notes[-1] += " " + line.strip()
        else:
            raise ValueError(f"release_notes.NOTES, line {number}: {line!r} isn't a version, a part or a note")
    return releases


def releases(maker: bool) -> list[dict]:
    """NOTES as this copy shows them: the maker's own only on the maker's copy, and no part with nothing in it."""
    out = []
    for release in parse(for_here(NOTES)):
        areas = []
        for area in release["areas"]:
            notes = {kind: [n.replace(MINE, "").strip() for n in lines if maker or not n.startswith(MINE)]
                     for kind, lines in area["notes"].items()}
            if any(notes.values()):
                areas.append({"name": area["name"], "notes": notes})
        if areas:
            out.append({"version": release["version"], "areas": areas})
    return out


def note_version(store, now: str | None = None):
    """Which version is running, kept as Eclipse opens, so the notes can say which one it was updated from."""
    settings, now = store.settings, now or app_version().split(" ")[0]
    if not now[:1].isdigit() or settings.get(RUNNING) == now:  # (run from its source: no version)
        return
    if settings.get(RUNNING):
        settings[BEFORE] = settings[RUNNING]
    settings[RUNNING] = now
    store.schedule_save()


def seen(settings, version: str) -> set[str]:
    kept = settings.get(SEEN) or {}
    return set(kept.get("areas", ())) if kept.get("version") == version else set()


def mark_seen(store, version: str, area: str):
    areas = seen(store.settings, version)
    if area not in areas:
        store.settings[SEEN] = {"version": version, "areas": sorted(areas | {area})}
        store.schedule_save()


def _maker() -> bool:
    from .member_card import is_maker
    return is_maker()


class NativeReleaseNotes(QObject):
    """Drawn by SwiftUI (native/Sources/ReleaseNotes.swift)."""

    def __init__(self, browser):
        super().__init__(browser)
        self.browser, self.page = browser, None

    def state(self) -> dict:
        settings, found = self.browser.store.settings, releases(_maker())
        known = {name: (symbol, page) for name, symbol, page in AREAS}
        before, out = settings.get(BEFORE, ""), []
        for i, release in enumerate(found):
            looked = seen(settings, release["version"])
            out.append({"version": release["version"], "areas": [
                {"name": area["name"], "symbol": known.get(area["name"], ("circle", ""))[0],
                 "settings": known.get(area["name"], ("", ""))[1],
                 "unseen": i == 0 and area["name"] not in looked,  # (dots for the newest only)
                 "groups": [{"kind": kind, "title": title, "notes": area["notes"][kind]}
                            for kind, title in KINDS.values() if area["notes"][kind]]}
                for area in release["areas"]]})
        version = app_version().split(" ")[0]
        if not version[:1].isdigit() and found:  # (run from its source: what it'll be)
            version = found[0]["version"]
        return {"app": f"{brand.NAME} {version}", "updated": f"Updated from {before}" if before else "",
                "releases": out}

    def show(self):
        self.page = native.NativePage({
            "page": "release_notes", "title": "Release Notes", **self.state(), "width": 800, "height": 600,
            "min_width": 640, "min_height": 420, **native.theme_state(self.browser.theme)}, self)
        self.page.action.connect(self._act)

    def _act(self, name, event):
        if name == "close":
            self.close()
        elif name == "seen":
            mark_seen(self.browser.store, str(event.get("version", "")), str(event.get("area", "")))
        elif name == "settings":
            self.browser.open_settings(str(event.get("page") or "general"))

    def raise_(self):
        if self.page is not None:
            self.page.front()

    def close(self):
        if self.page is not None:
            self.page.close()

    def isVisible(self) -> bool:
        return self.page is not None and self.page.is_open()


class ReleaseNotes(FadesIn, QWidget):
    """The same in Qt, where there are no native pages."""

    def __init__(self, browser):
        super().__init__(None, Qt.WindowType.Window)
        self.browser = browser
        self.setWindowTitle("Release Notes")
        self.setProperty("panel", True)
        self.setStyleSheet(stylesheet(browser.theme))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(800, 600)
        self.setMinimumSize(600, 400)
        layout, row = QVBoxLayout(self), QHBoxLayout()
        layout.setContentsMargins(18, 18, 18, 14)
        self.list, self.text = QListWidget(), QTextBrowser()
        self.list.setObjectName("SettingsNav")  # (as Settings' and the Library's)
        self.list.setFixedWidth(250)  # ("Ask About This Page", with a version, whole)
        quiet_scrollbars(self.list)
        self.text.setObjectName("Answer")
        self.text.setOpenLinks(False)
        quiet_scrollbars(self.text)
        row.addWidget(self.list)
        row.addWidget(self.text, 1)
        layout.addLayout(row, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        newest = None
        for release in releases(_maker()):
            newest = newest or release["version"]
            for area in release["areas"]:
                name = area["name"] + ("" if release["version"] == newest else f"  ·  {release['version']}")
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, (release["version"], area))
                font = item.font()
                font.setBold(release["version"] == newest
                             and area["name"] not in seen(browser.store.settings, newest))  # (not looked at yet)
                item.setFont(font)
                self.list.addItem(item)
        self.list.currentItemChanged.connect(self._picked)
        self.list.setCurrentRow(0)
        self._newest = newest

    def _picked(self, item, _before=None):
        if item is None:
            return
        version, area = item.data(Qt.ItemDataRole.UserRole)
        parts = [f"## {area['name']}"]
        for kind, title in KINDS.values():
            if area["notes"][kind]:
                parts += [f"### {title}", "\n".join(f"- {note}" for note in area["notes"][kind])]
        self.text.setMarkdown("\n\n".join(parts))
        font = item.font()
        font.setBold(False)
        item.setFont(font)
        if version == self.list.item(0).data(Qt.ItemDataRole.UserRole)[0]:  # (the newest's: the ones with a mark)
            mark_seen(self.browser.store, version, area["name"])


def window_for(browser):
    return NativeReleaseNotes(browser) if native.available() else ReleaseNotes(browser)

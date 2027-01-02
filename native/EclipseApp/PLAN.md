# Eclipse for iPhone and iPad: the plan

*Approved January 1, 2027. Step 1 is built, and most of step 2, begun early because you asked. Neither has run on a real iPhone yet.*

Made of the system's own controls wherever there is one, so it runs well and behaves as you'd expect.

## The idea

Your Spaces and tabs from your computers, in a browser that feels made for the phone. It's its own app written in Swift, not
the Mac app made smaller. Where something only makes sense on a computer, it's left out rather than squeezed in.

## What there was before

- **A small app that only looked** (this folder): it showed your Spaces, pinned tabs, folders and Favorites from the sync
  folder, and opened pages in Safari's view.
- **EclipseKit**: reads, checks and merges what Sync writes, by the same rules as the computers. It's tested on every push.

Both are kept, around a real browser.

## What can't be the same

- **Pages are drawn by Apple's engine, not Chromium.** Apple allows other engines only in the EU and Japan. So a page can look
  or act a little differently from the Mac, and Chrome extensions don't come along.
- **Ask Claude doesn't come along** as it is: on a computer it goes through Claude Code, which a phone can't run.
- **Sign-ins don't sync.** You sign in to each site once on the phone.

## What it keeps

| | |
|---|---|
| **Spaces** | Swipe between them, each in its own colors, with pinned tabs, folders and Favorites |
| **Today's tabs** | Open tabs below the pinned ones, tidied away after a while, as on the Mac |
| **One search bar** | At the bottom, by your thumb: addresses, the web, your open and pinned tabs, and history |
| **Your other computers' tabs** | Listed, to carry on with here, and the phone's listed on them (if you turn that on) |
| **Private tabs** | Nothing kept |
| **Everyday things** | Back by swiping, find on page, share, downloads into Files, desktop site, larger text, video in a small window |
| **Ad and tracker blocking** | From the same lists. YouTube's ads are a separate job and may not be possible |
| **On iPad** | The sidebar beside the page, two pages side by side, keyboard shortcuts, several windows |

## What it leaves out

- **For good, or until you ask:** Moons, Easels, web panels, extensions, the VPN, scripts and recipes, My Apps and terminal
  links, sidebar editing, tab previews.
- **Later, if they earn it:** Constellations (first reading one and adding a page to it, never the whole editor), a
  "Send to Eclipse" button in other apps' Share menu, Home Screen widgets, separate sign-ins for each Space.
- **Shown, but run on a computer:** Live Folders, by name.

## How your Spaces get there

**Through the iCloud Drive folder Sync already uses.** You pick it once, the first time the app opens.

- It works today, needs nothing from Apple, and the computers need no new version for it.
- The phone gets a file of its own in that folder, as each computer does, so it never writes over theirs.
- The cost: changes arrive when you open the app, not the moment they're made.
- The other way (Apple's own sync service) is quicker, but Windows and Linux couldn't join in. It can be added later.

**Themes and settings you choose on the phone stay on the phone** until step 4. They're kept under the Mac's own names, so they can
go back then.

**At first the phone only reads.** Pinning, renaming and moving things from the phone comes in its own step, after the merging
has been tested with pretend computers, because a mistake there could change the Spaces on your Mac. (The Mac already keeps
backups from before Sync changes anything.)

## The steps

Each ends with something you can use, and you try it before the next one starts.

1. **A browser.** *(Built.)* Tabs, each a card with its page's picture, the search bar, Today, private tabs, downloads, find on page; your
   tabs are there when you come back. An icon, tests that run on every push, and running on your own iPhone.
2. **Your Spaces.** *(Built, but for your other computers' tabs.)* Pinned tabs and Favorites open as tabs that remember their
   place; swiping between Spaces, each with its own tabs, theme and settings; your other computers' tabs. Each Space's page is a
   home page too: a greeting under an eclipse in its colors, the sites you visit most, what you closed last, and sites' own
   icons. With no Spaces synced there's one of Eclipse's own.
3. **iPad.** The sidebar, two pages side by side, the keyboard, several windows.
4. **Changes go back.** Pin, unpin, rename and move from the phone or iPad, and see it on the Mac.
5. **Daily use.** Ad blocking, being the default browser, passkeys.
6. **Other people.** TestFlight first, then the App Store if you want it.

## What needs you

- **Step 1:** plug in your iPhone once, with Developer Mode on, and run `./run.sh --ios-device`.
- **Step 2:** *(Done.)* Sync is on on your Mac, and your Spaces show on your iPhone.
- **Step 5:** ask Apple, with their form, for permission to be a default browser. I'll write the answers; you send it. Passkeys
  on websites most likely depend on that permission too, which I couldn't confirm in Apple's own pages.
- **Step 6:** an App Store listing, if it gets that far.

## Choices I made for you

- **iOS and iPadOS 26 or later.** Older versions would mean building some screens twice. If a device of yours is stuck on an
  older one, this changes.
- **iPhone first, then iPad.** The phone is the harder fit, and the iPad then grows out of it.
- **Pages use `WKWebView`**, Apple's full web view, not the newer SwiftUI one, which is reported to lack downloads, printing
  and links that open a new tab.

## Sources

- [Apple: preparing your app to be the default browser](https://developer.apple.com/documentation/xcode/preparing-your-app-to-be-the-default-browser)
- [Apple: other browser engines in the EU](https://developer.apple.com/support/alternative-browser-engines) and
  [in Japan](https://developer.apple.com/support/alternative-browser-engines-jp)
- Developers on what the SwiftUI web view lacks: [new windows and printing](https://developer.apple.com/forums/thread/800440),
  [downloads](https://developer.apple.com/forums/thread/814801)
- On passkeys in other browsers: [Apple's developer forum](https://developer.apple.com/forums/thread/837755) (seen only in search
  results, not read)

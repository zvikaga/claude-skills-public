# Trips

Reads your travel booking emails in Gmail and builds a private "Trip Book" page: itinerary by day, booking
details, costs in your currency, and a log of changes and cancellations. It can also turn a picture of an
itinerary into ordered stops, and email you alerts about new bookings and changes.

## What you need
- An AI coding agent that supports skills (`SKILL.md`) and can run commands on your computer, such as Claude Code
  or OpenAI Codex. A chat-only website can't run it, because it needs your local files and Google sign-in.
- A Mac and Python 3.10 or newer (only tested on macOS)
- A Gmail account, and about 15-30 minutes for a one-time Google setup

### What differs between agents
| | Claude Code | Codex and other agents |
|---|---|---|
| Read emails, build itinerary, costs, change log | Yes | Yes |
| Trip Book page | Published as a private web page | A file on your computer, opened in your browser |
| Add plans, notes and images | On the page or in chat | In chat (images need a model that can see them) |
| Email alerts (optional) | Yes | Yes |

So far the skill has only been used with Claude Code. Support for other agents is new and untested: reports are welcome.

## Install
1. Install the skills from this repository: see the [main README](../README.md#install). This skill needs the
   `trips` and `google-api` folders side by side.
2. Create your own Google project and sign-in file: follow [google-api/README.md](../google-api/README.md). Never
   use or share someone else's `credentials.json` or token files.
3. Start a new session and type `/trips` in Claude Code, or ask "run the trips skill" in another agent. It asks for your address, currency and home airport.

**Claude Code:** if publishing the page is refused because of file access, add your data folder
(`~/Library/Application Support/trips`) to `permissions.additionalDirectories` in `~/.claude/settings.json`.

That setting lets Claude read and write that one folder without asking. It is optional: only add it if publishing
is refused, and remove it whenever you like.

**Try it first:** `/trips demo` builds a sample page from made-up bookings, with no Google setup.

Type `/trips help` for the list of things it can do.

## Good to know
- Google shows an "unverified app" screen, because the app is your own project. In Google's Testing mode you
  sign in again about once a week.
- Gmail access is read-only. In Drive, the skill only sees files it created.
- **Codex:** its sandbox may block the network or your data folder (`~/Library/Application Support/trips`). Allow both.
- **Privacy:** the text of your travel emails (names, booking codes, addresses) is processed by the AI
  service your agent uses. Your data
  is kept on your computer and in a "Trips data" folder in your own Drive. Currency lookups go to
  frankfurter.dev (or open.er-api.com) and weather lookups to open-meteo.com, without names or booking details.
  The page loads its fonts from Google Fonts. Details: [PRIVACY.md](PRIVACY.md).
  Itinerary images also use web search and project-osrm.org (driving times), with public place names or coordinates.
- The optional alerts are a separate Google Apps Script that you install yourself. It needs broader Gmail
  permission, to add a label and send you the alert.
- The list of airlines and booking sites is in `config.json` (`senders`). Add any that are missing.
- Check important times and prices against the original booking.

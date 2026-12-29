# Trips: a skill for Claude Code

Reads your travel booking emails in Gmail and builds a private "Trip Book" page: itinerary by day, booking
details, costs in your currency, and a log of changes and cancellations. It can also turn a picture of an
itinerary into ordered stops, and email you alerts about new bookings and changes.

## What you need
- Claude Code, signed in to a Claude account (the page is published as a private Claude artifact)
- A Mac and Python 3.10 or newer (only tested on macOS)
- A Gmail account, and about 15-30 minutes for a one-time Google setup

## Install
1. Download this repository (green **Code** button → Download ZIP, or `git clone`), open a terminal in its folder,
   and copy **both** folders, `trips` and `google-api`, into `~/.claude/skills/`. They must sit side by side.
   If you already have a `google-api` folder there, don't overwrite it.

   ```bash
   mkdir -p ~/.claude/skills && cp -Rn trips google-api ~/.claude/skills/
   ```
2. Create your own Google project and sign-in file: follow `google-api/README.md`. Never use or share someone
   else's `credentials.json` or token files.
3. Start a new Claude Code session and type `/trips`. It asks for your address, currency and home airport.

If publishing the page is refused because of file access, add your data folder
(`~/Library/Application Support/trips`) to `permissions.additionalDirectories` in `~/.claude/settings.json`.

## Good to know
- Google shows an "unverified app" screen, because the app is your own project. In Google's Testing mode you
  sign in again about once a week.
- Gmail access is read-only. In Drive, the skill only sees files it created.
- **Privacy:** the text of your travel emails (names, booking codes, addresses) is processed by Claude. Your data
  is kept on your computer and in a "Trips data" folder in your own Drive. Currency lookups go to
  frankfurter.dev and weather lookups to open-meteo.com, without names or booking details.
  Itinerary images also use web search and project-osrm.org (driving times), with public place names or coordinates.
- The optional alerts are a separate Google Apps Script that you install yourself. It needs broader Gmail
  permission, to add a label and send you the alert.
- The list of airlines and booking sites is in `config.json` (`senders`). Add any that are missing.

## Reporting a problem
Don't paste real booking emails, confirmation codes, `credentials.json`, token files or your data folder into an
issue. Replace personal details with made-up ones first.

## License
MIT, see [LICENSE](LICENSE). A personal project, not affiliated with Anthropic, Google or any travel company.
Check important times and prices against the original booking.

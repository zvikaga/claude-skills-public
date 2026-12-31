# Trips

Reads the travel booking emails in your Gmail and builds a private "Trip Book" page: itinerary by day, booking
details, costs in your currency, and a log of changes and cancellations.

## Try it without any setup
Install the plugin in Claude Code, then ask for the demo. It shows a sample Trip Book with made-up bookings.

```
/plugin install trips --marketplace zvikaga/claude-skills-public
/trips:trips demo
```

## Examples
- "Update my trips" reads new booking emails and refreshes the Trip Book.
- "Show me the trips demo" builds the sample page, with no sign-in.
- "Add a day trip to Sintra on 3 May to my Lisbon trip" adds your own plan to the itinerary.
- "Add this itinerary to my trip", with a picture attached, turns it into ordered stops with directions, fees, opening
  hours and weather.

## What you need for your own trips
- Claude Code on a Mac, with Python 3.10 or newer. Other systems are untested.
- A Gmail account and your own Google Cloud project. The one-time setup takes about 15-30 minutes, and Claude walks you
  through [the steps](skills/trips/references/google-setup.md).
- Google shows an "unverified app" screen, because the app is your own project. In Google's Testing mode you sign in
  again about once a week.

## What it runs, reads and sends
- **Runs:** Python scripts on your computer, in their own virtual environment. Setup installs Google's API libraries,
  a PDF reader and [skills-gauth](https://pypi.org/project/skills-gauth/) (the sign-in code, by the same author) from PyPI,
  with exact versions and checksums.
- **Reads:** travel emails in Gmail (read-only), and in Drive only the files it created.
- **Stores:** booking details in `~/Library/Application Support/trips` and in a "Trips data" folder in your own Drive.
- **Sends to Claude:** the text of those travel emails, including names, addresses and booking codes. The Trip Book is
  published as a private Claude artifact.
- **Sends to other services, without names or booking details:** currency codes and dates to frankfurter.dev, or a
  currency code to open.er-api.com; coordinates and dates of planned stops to open-meteo.com. For itinerary images also
  public place names to web search and coordinates to project-osrm.org. The page loads its fonts from Google Fonts.
- **Optional email alerts:** a separate Google Apps Script that you install yourself. It needs wider Gmail permission, to
  add a label and send you the alert.

The authors receive none of your data. Full details, including how to delete everything: [privacy policy](PRIVACY.md).

## Without the plugin, or with another agent
Copy `skills/trips` into your agent's skills folder ([how](../../README.md#install)). Then the command is `/trips`.
Agents other than Claude Code, such as OpenAI Codex, need to run commands on your computer. Support for them is new and
untested:
- The Trip Book is a file that you open in your browser, not a private web page. Add plans, notes and pictures in chat.
- A sandbox may block the network or the data folder `~/Library/Application Support/trips`. Allow both.

## If something doesn't work
- **Publishing the page is refused:** Claude Code may not have access to the data folder. You can add
  `~/Library/Application Support/trips` to `permissions.additionalDirectories` in `~/.claude/settings.json`. This lets
  Claude read and write that one folder. It is optional; without it, open the page from your computer instead.
- **`access_denied` at sign-in:** add your address as a test user of your Google project.
- **A booking is missing:** add the company's domain to `senders` in `config.json`, or label the email `Trips`.
- Check important times and prices against the original booking.

Questions and problems: [open an issue](https://github.com/zvikaga/claude-skills-public/issues). Issues are public, so leave
out real emails, booking codes and sign-in files. A personal project, not affiliated with Anthropic, Google or any
travel company.

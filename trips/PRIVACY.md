# Privacy policy: Trips

Last updated: 31 December 2026

Trips runs on your computer, through your own AI agent and your own Google project. Its authors run no server and
receive none of your data: no analytics, no telemetry.

## What it reads
- **Gmail (read-only):** emails that match the travel senders and subjects in `config.json`, or that you labelled
  `Trips`, since the date you chose. This includes their PDF and calendar attachments. A matching email can turn out
  not to be about travel.
- **Google Drive:** only files the skill created itself.
- **What you add:** plans, notes, links and itinerary images.

It uses this only to build your itinerary, costs and change log, and never for advertising or for training models.

## Where it is kept
| Data | Place |
|---|---|
| Booking details: names, dates, addresses, confirmation codes, prices, email subjects and links | `~/Library/Application Support/trips` on your computer, and the "Trips data" folder in your own Drive |
| Text of new emails | `pending/` in that local folder, deleted once processed |
| Google sign-in tokens | `~/.config/google-api` on your computer |
| The Trip Book page | A private Claude artifact, or a file on your computer. Others see it only if you share it |

## Who receives data
| Service | What it gets | When |
|---|---|---|
| Your AI provider (Anthropic, for Claude) | Text of matching emails, your images and requests, the published page | Every run. Its own privacy terms apply |
| Google (Gmail, Drive) | Requests with your own sign-in; the synced files | Every run |
| frankfurter.dev | Currency codes and a date | Converting prices |
| open.er-api.com | A currency code | When frankfurter.dev has no rate |
| open-meteo.com | Coordinates of planned stops, and dates | Weather for planned stops |
| project-osrm.org | Coordinates of public places | Driving times, only for itinerary images |
| Web search and the sites it finds | Names of public places | Only for itinerary images |
| Google Fonts | A normal web request, including your IP address | Opening a Trip Book page |

Like any web request, each of these also shows your IP address, or your AI provider's. Names, booking codes and email
text go only to your AI provider and your own Google account. Links on the page, such as maps, open only when you
click them.

**Optional email alerts:** a separate Google Apps Script that you install in your own Google account. It labels travel
emails and sends their subject, sender, date and link to the address you chose. It needs wider Gmail permission.

## How long, and how to delete
Data stays until you delete it. To remove everything:
1. Delete `~/Library/Application Support/trips` and the "Trips data" folder in Drive.
2. Delete the published pages in Claude, if there are any.
3. Delete the alerts script at script.google.com, if you installed it.
4. Remove your project's access at https://myaccount.google.com/permissions, and delete its tokens in
   `~/.config/google-api` (other skills may share that folder).

What your AI provider keeps is governed by its own terms and your settings there.

## Other people and children
Booking emails can name the people you travel with. Ask before you share a page that shows their details. Trips isn't
intended for people under 18.

## Contact
Questions or security concerns: https://github.com/zvikaga/claude-skills-public/issues. Issues are public, so don't
include personal details. Changes to this policy appear in this file's history.

**trips** reads your travel booking emails and builds a private Trip Book: itinerary by day, costs, and a log of changes.

| Type | What it does |
|---|---|
| `/trips` | Read new booking emails and update everything |
| `/trips` + a picture | Turn a picture of an itinerary into ordered stops in the matching trip |
| `/trips add mailbox <address>` | Also read another Gmail account (its owner signs in once) |
| `/trips since 2026-01-01` | Read emails from an earlier or later date |
| `/trips rebuild` | Rebuild the pages without reading email |
| `/trips listener` | Set up free email alerts for new bookings, changes and cancellations |
| `/trips demo` | Show a sample Trip Book with made-up bookings. No setup or sign-in |
| `/trips help` | This screen. Changes nothing |

Installed as a plugin? The command is `/trips:trips`.

You can also just ask, for example "the Rome hotel was cancelled, no charge", "add a day trip on 3 May", or "include prices on the Rome page for partners".

**Good to know**
- Gmail access is read-only.
- Every upcoming trip gets its own page for trip partners, without codes and prices. It stays private until you share it.
- Check important times and prices against the original booking.

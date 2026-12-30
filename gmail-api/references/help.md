**gmail-api** handles bigger Gmail jobs: searching, downloading attachments in bulk, and working through many emails at once.

Ask in your own words after the command:

| Example | What it does |
|---|---|
| `/gmail-api list invoices from 2025` | Search only: a list with date, sender, subject and link |
| `/gmail-api download all PDF receipts from example.com since 2024-01-01` | Save the attachments in a folder per year, with an index |
| `/gmail-api who emailed me most this year?` | Counts and summaries |
| `/gmail-api label all newsletters as Reading` | Label, archive or mark as read, after you confirm |
| `/gmail-api help` | This screen. Changes nothing |

**Good to know**
- Searching and downloading are read-only. Sending, or changing many emails, needs another Google permission, and you are asked first.
- Emails without attachments are saved as web pages, unless you say to skip them.
- For broad searches, look at the list first and then download.

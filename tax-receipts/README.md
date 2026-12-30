# Tax receipts (Israel)

Collects the paperwork for an Israeli tax refund: donation receipts (section 46), yearly insurance and pension
reports, and Form 106. It searches your Gmail and one Google Drive folder, sorts the documents into a folder per
year as clearly named PDFs, builds a summary Excel, and lists what seems to be missing.

It only organizes documents. It doesn't file anything with the tax authority, and it isn't tax advice: check the
results, especially the amounts and years, before you submit them.

## Before you start: it cleans the Drive folder
Use a Drive folder kept **only** for these documents. Anything in it that doesn't belong to the years you ask for is
moved to Drive's trash, where you can restore it for 30 days. You first get a list of every change, and nothing is
deleted permanently. My Drive itself is refused.

## What you need
- An AI coding agent that supports skills (`SKILL.md`), can run commands on your computer and can look at images,
  such as Claude Code or OpenAI Codex. A chat-only website can't run it.
- A Mac with Python 3.10 or newer, and Chrome, Chromium, Edge or Brave (used to make PDFs). Windows and Linux
  aren't supported.
- Gmail, Google Drive, and about 15-30 minutes for a one-time Google setup.

So far it has only been used with Claude Code. Nothing in it depends on Claude Code, but other agents are untested:
reports are welcome.

## Install
1. Install the skill from this repository: see the [main README](../README.md#install). It needs the `tax-receipts`,
   `gmail-api` and `google-api` folders side by side.
2. Create your own Google project and sign-in file: follow [google-api/README.md](../google-api/README.md). Never
   use or share someone else's `credentials.json` or token files. If you already did this for another skill here,
   just run the `pip install` line from that page again.
3. Start a new session and type `/tax-receipts 2025` in Claude Code, or ask "run the tax-receipts skill for 2025" in
   another agent. It asks for the Drive folder and Gmail address(es).

Optional: to avoid being asked each time, copy [profile.example.json](profile.example.json) to
`~/.config/tax-receipts/profile.json` and fill it in.

## Good to know
- **Google permissions:** Gmail is read-only. Drive needs full access, because the skill also has to see files that
  you or others uploaded. Its script for moving and trashing files only accepts files inside the folder you chose.
- **Privacy:** the text and images of your documents (names, ID numbers, salary, insurance) are processed by the AI
  service your agent uses. Copies stay in a temporary folder on your computer until you remove them; the skill
  offers to do that at the end.
- **Links in emails:** it only opens links from a short list of known Israeli receipt services. Remote pictures in an
  email may load while it is turned into a PDF, as when you open the email.
- **Several mailboxes**, for example a spouse's: each owner signs in themselves.
- **Codex:** its sandbox may block the network, the browser or a folder. Allow them.

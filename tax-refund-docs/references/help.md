**tax-refund-docs** gathers your tax-refund documents from Gmail and one Google Drive folder, sorts them into a folder per year as PDFs, builds a summary Excel and lists what seems to be missing.

| Type | What it does |
|---|---|
| `/tax-refund-docs 2025` | Collect and sort the documents for 2025 |
| `/tax-refund-docs 2024 2025` | Several years at once |
| `/tax-refund-docs 2024-25 <country>` | A tax year that spans two calendar years |
| `/tax-refund-docs undo` | Reverse the last run's changes in Drive (you see the list first) |
| `/tax-refund-docs help` | This screen. Changes nothing |

You can add the country, Drive folder link and Gmail addresses after the years. What you leave out comes from your saved settings, or you are asked.

**Good to know**
- Use a Drive folder kept only for these documents: loose files that don't belong to the years you ask for go to Drive's trash, where they can be restored for 30 days. Folders of other years are never touched. You see the full list before anything changes.
- Israel is included. For another country, the rules are drafted with you from the tax authority's website first.
- It organizes documents. It doesn't file anything and isn't tax advice.

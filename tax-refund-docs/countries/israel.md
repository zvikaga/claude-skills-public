# Israel

Used for real. Settings for the scripts are in `israel.json`. Tax year: January to December.

## What to collect
| Document | Where it goes | Sheet |
|---|---|---|
| Donation receipts for the section 46 credit (סעיף 46) | year folder | `donations` |
| Insurance, pension and savings yearly reports (דוח שנתי) | year folder | `insurance` |
| Form 106 (טופס 106), one per employer, per spouse, per year | `root`, named `Form 106 <year> <employer>` | none |

## Rules
1. **Donations belong to the year the money was paid**, not when the receipt was issued: the credit goes by payment
   year. Card receipts list a transaction date and a later charge date - use the transaction date.
2. **Annual beats monthly**: the consolidated receipt is called קבלה מרכזת / ריכוז קבלות, or is one receipt listing a
   year of standing-order payments.
3. **Insurance and pension reports** (life, mortgage-life, health, nursing, gemel, hishtalmut, gemel lehashkaa) go to
   the year they cover ("דוח שנתי לתקופה 1.1.X-31.12.X", report date 31.12.X) - never the file name or download date.
   Sum: insurance = premiums paid in the year; savings funds = deposits in the year (0 if none; note the
   employee/employer split). File name: `<insurer> <policy type>`.
4. Link-only report emails → year folder, sum blank, ask the user to download the PDF.
5. Purchases with VAT that aren't donations, and tax-authority notices → `trash`.

## Noise
- "תרומה" also matches parasha newsletters ("פרשת תרומה").
- Payment platforms (rivhit, grow, ezcount, cardcom, morning) send receipts for unrelated businesses too.
- Hebrew PDFs often have reversed or junk text: look at the rendered image.

## Gap check
- Instalments and standing orders: "תשלום 3/12", "הוראת קבע".
- Consolidated receipts: search "ריכוז הקבלות", "קבלה מרכזת". Nedarim Plus summaries arrive mid-January as
  "ריכוז הקבלות שלך מתאריך 1/1/X - 12/31/X" with a download link.
- Payslip notices from an employer in the year mean a Form 106 from it is expected. Payslip query:
  `("תלוש שכר" OR "תלוש" OR payslip) after:<year>/01/01 before:<year+1>/01/01`

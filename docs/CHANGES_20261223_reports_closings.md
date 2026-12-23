# 23-12-2026 - Reports, closings, bank reconciliation, help (version 2.9.151)

## Financial Reports
- Six groups: Overview, Financial Statements, Budget & Projection, Cash Flow, Clients & Suppliers, Analysis. The 18 earlier reports are all there.
- **CFO Summary**: figures on top, points of attention, results against the budget and last year, cash and working capital, full-year forecast, next six months of cash, main clients and suppliers. The rules behind "Attention" are written on the report.
- **Budget Performance**: month, year to date and full year against the company budget, by line, by month and by account; accounts posted without a budget. Forecast = actual months + the budget of the months left (or + the average of the actual months).
- **Cash Flow Statement**: each month by origin (customers, suppliers, salaries, taxes, fixed assets, capital and loans), from the posted entries on 51 / 53. Closing cash is the ledger balance; a conversion difference has its own line.
- **12-Month Forecast**: from the saved budget, else the same month one year before (12 known months), else the average. Collections and payments follow the days in the open balances. Investments, taxes and loans are typed under Planned payments (kept on the computer, per company). VAT is not estimated.
- **Top Clients & Suppliers**: HT + VAT = Total in USD and in LBP, each document at the rate of its date, credit notes deducted. Expenses without a supplier are not included.
- **Financial Statements** left the Business Reports list and have their own page. Business Reports shows only the choices of the report selected.
- Reports with several tables show them one at a time; figures are on the right. Excel and PDF keep every table.

## Closings
- **Closing accounts** (Quarterly VAT, Profit & Loss): VAT to pay, VAT to recover, VAT not deductible, profit, loss. The result accounts could not be changed before (138 / 139).
- **Close VAT of the Quarter**: saves the return and posts the closing voucher. Pressing it again posts nothing twice.
- **Close the year**: open VAT quarters (when ticked), stock variation, 6 & 7, opening. If a step fails, both years go back to what they were.
- When a year is opened, its opening vouchers are compared with the year before; the update is offered, or done without a question when ticked.
- Saving a VAT return now posts its closing voucher whenever "Close the VAT automatically" was saved, also without one VAT account per customer / supplier.

## Bank reconciliation
- After the import the program matches: same cheque / document number and amount (up to 120 days), same amount within 5 days, one bank movement for 2 to 4 book lines when only one combination exists.
- Bank charges and interest are proposed; a line booked with "Same account next time" is booked by itself next time (Rules shows and deletes them).
- Corrected: automatic matching stopped with an error when a movement of the same amount but the other direction was near; draft entries counted in the book balance; matching an account line kept in another currency compared the wrong amount.

## Screens
- Help and F1: write a word (English, Arabic, French or Arabic in Latin letters), read the steps, press Take me there.
- Side menu: only the item under the mouse is lighter, and the open page is bold with its dark icon. On Windows the items passed over stayed lighter.
- Labels, boxes and buttons of a toolbar share one middle line.

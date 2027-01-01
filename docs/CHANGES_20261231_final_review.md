# 2.9.170

- Every screen was opened in an invented company and every button, list and tick box was pressed (about 5,800 actions). What failed was corrected:
- Quarterly VAT > Filing Worksheet (PDF / Excel / screen) failed as soon as the quarter had a document.
- Purchases > Auto Calculate failed on an empty form.
- Advanced Local OCR: not used when the normal reading is already complete; lines are found on a smaller copy (faster); after one photo that takes too long, the next ones use the built-in reader at once.
- Settings > Accounting Settings: every one of the 24 financial reports can be hidden, for the company or only for you. Nothing is hidden unless you untick it.
- Cash Flow, Cash Flow Outlook, Quarterly Cash Flow, Cash Budget and 5-Year Cash Forecast: a transfer between cash and bank is no longer counted as money in and money out (the net was right).
- DOE in USD: an account that holds dollars and another currency (a cash box with USD and LBP) is no longer left out; its other currency is revalued.
- Comparative Trial Balance: the opening balances of the year are in the Opening column, not in Movement.
- 13-Week Cash Forecast: receipts, payments and credit notes are taken off what is open (a paid invoice was still counted); the VAT to pay is net of the VAT of the purchases.
- Management Pack: the ageing uses the rate of each document, so it agrees with the balance sheet.
- Bank statement import: two equal lines of one day are both kept; the same statement imported twice is still not doubled.
- R5 / R6 / R10 of salaries in USD: the NSSF is the exact LBP amount, as in the NSSF table. End of service: complete years, the last day included.
- Show currency (Financial Reports and Profit & Loss): when USD, LBP or EUR is chosen, Nanza asks: every currency converted to it, or only the entries made in it. The choice stays above the reports and is written on the PDF / Excel.
- Exchange rates: the online rate and the rate typed by hand are two separate columns; the typed one is used (the last one typed, no average). "Remove Typed Rate" goes back to the online rate.
- Purchase Invoice in Arabic could stop answering (the page resized itself without end). Corrected for every scrolling page.
- Less text on the screens: the long search hint of every table and two help lines of Import are now tips under the mouse.

# 2.9.169

- Read with Azure is in Import too (so also for the Documents Folder): select the photos, press it, and after a Yes that names the files they are read by your own Azure account. The other rows stay as they are; a photo that Azure could not read stays too, with the reason. Without an account and key nothing is sent.
- The Law Update button is on the first line only when a law came down (red, with the number, until you open Law Update or put the figures in the settings) or when the transport of a month waits (Transport MM-YYYY). The list is always in Settings > Law Update.
- Tax & NSSF Settings: "Load Lebanese Law 2024-2027" follows the year that is open. It no longer puts the transport back to 450,000: Decree 4021 and the months you typed stay.
- Import: a blue "Connect Azure" button. Import > Photo Readers: install the free Advanced Local OCR, or connect your own Azure (open the account, create the reader, paste the key, test the connection).
- Buttons: the light buttons have a soft blue-grey fill, so they look like buttons on Windows (the thin border is not drawn there).
- Advanced Local OCR: uses up to 4 processor threads and waits up to 4 minutes for a photo; when it fails, the built-in reader is used.
- Advanced Local OCR: a VAT as large as the total (a figure of the table) is not used; the amounts of the first reading stay, or the cells are empty.

# 2.9.168

- Photos and scans are read better: a grey photo that fills the picture, a coloured form, and the invoice number that most readings agree on.
- The total is compared with the amount written in English words. One wrong figure (38,409 / 35,409) is corrected and said; other differences are left to you.
- The pages "Page 1 of 3 ... Page 3 of 3" are one invoice. Small figures (9 + 1 = 10) are no longer taken as amounts, and "Total after VAT" is not the VAT.
- An invoice your own company issued is suggested as Sales, with the customer. When almost nothing was read, no type is suggested.
- Asset from an invoice: after an error the window stays and nothing goes on as if it was saved; when the purchase is not booked, the reason is shown with Retry.

# 2.9.167

- Documents Folder (new button at the top): choose one main folder; each company gets its own folder in it. Drop invoices there (PDF or photo) or choose the company in the window. The program reads them and prepares one line each in Import. You review and save; the files stay in the folder.
- The type is suggested with its reason and account: asset (computers, furniture, vehicles, machines, installations), expense, or goods. A supplier already entered is filled like its last invoice.
- Search an Example (Import): opens the browser with the words of the item only, after your Yes.
- Import from PDF: the VAT of electricity, water, telephone, internet and gasoline is not recovered from 10-02-2026, as in Purchases and Expenses. It was recovered here.
- Import from PDF: the invoice of an asset is also booked (asset and VAT / supplier), once, and linked to the asset register, after your Yes. It was in the register only.
- Import from PDF: a document of another year than the one open is marked.
- Narrow window: the four buttons of the payroll form stay side by side, a name stays beside its box, and the page becomes narrow with the window.

Asset or expense: ordinary maintenance is an expense, what adds value is capitalised (PwC Worldwide Tax Summaries, Lebanon, Corporate - Deductions, read 31-12-2026). Accounts: class 22 of the chart. A suggestion only.

# 2.9.166

- Journal Voucher: when several accounts start with the number typed, Enter opens the account search with that number. It did nothing.
- Law Update: the window says which month of transport is not entered; the button was red without a reason in the window.
- Name search: type a customer, supplier or account name and press Enter. If it is not in the list, the program asks and creates it there (sales invoice, purchase, payment and receipt, account search).
- Payroll: an employee can have a salary in two currencies, a part in USD and a part in LBP. Tax and NSSF are on both parts together; each part is paid in its currency.
- Narrow window: rows of buttons, the payroll form, the NSSF and MOF forms and the asset accounts continue on a second line instead of being cut on the right.
- Law Update: the average gasoline price of a month is for the transport of the same month.

Transport: Decree 4021 of 14-10-2026 uses the average gasoline price of the month itself. Checked 31-12-2026: only the average of October 2026 was found; November and December are not entered.

Found in the review of 2.9.165 on Windows, 31-12-2026, in a test company.

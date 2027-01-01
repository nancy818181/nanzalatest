# NANZA Accounting

Python desktop accounting, company-scoped data service, and a Flutter mobile companion.

## Version 2.9.170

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

## Version 2.9.169

- Read with Azure is in Import too (so also for the Documents Folder): select the photos, press it, and after a Yes that names the files they are read by your own Azure account. The other rows stay as they are; a photo that Azure could not read stays too, with the reason. Without an account and key nothing is sent.
- The Law Update button is on the first line only when a law came down (red, with the number, until you open Law Update or put the figures in the settings) or when the transport of a month waits (Transport MM-YYYY). The list is always in Settings > Law Update.
- Tax & NSSF Settings: "Load Lebanese Law 2024-2027" follows the year that is open. It no longer puts the transport back to 450,000: Decree 4021 and the months you typed stay.
- Import: a blue "Connect Azure" button. Import > Photo Readers: install the free Advanced Local OCR, or connect your own Azure (open the account, create the reader, paste the key, test the connection).
- Buttons: the light buttons have a soft blue-grey fill, so they look like buttons on Windows (the thin border is not drawn there).
- Advanced Local OCR: uses up to 4 processor threads and waits up to 4 minutes for a photo; when it fails, the built-in reader is used.
- Advanced Local OCR: a VAT as large as the total (a figure of the table) is not used; the amounts of the first reading stay, or the cells are empty.

## Version 2.9.168

- Photos and scans are read better: a grey photo that fills the picture, a coloured form, and the invoice number that most readings agree on.
- The total is compared with the amount written in English words. One wrong figure (38,409 / 35,409) is corrected and said; other differences are left to you.
- The pages "Page 1 of 3 ... Page 3 of 3" are one invoice. Small figures (9 + 1 = 10) are no longer taken as amounts, and "Total after VAT" is not the VAT.
- An invoice your own company issued is suggested as Sales, with the customer. When almost nothing was read, no type is suggested.
- Asset from an invoice: after an error the window stays and nothing goes on as if it was saved; when the purchase is not booked, the reason is shown with Retry.

## Version 2.9.167

- Documents Folder (new button at the top): choose one main folder; each company gets its own folder in it. Drop invoices there (PDF or photo) or choose the company in the window. The program reads them and prepares one line each in Import. You review and save; the files stay in the folder.
- The type is suggested with its reason and account: asset (computers, furniture, vehicles, machines, installations), expense, or goods. A supplier already entered is filled like its last invoice.
- Search an Example (Import): opens the browser with the words of the item only, after your Yes.
- Import from PDF: the VAT of electricity, water, telephone, internet and gasoline is not recovered from 10-02-2026, as in Purchases and Expenses. It was recovered here.
- Import from PDF: the invoice of an asset is also booked (asset and VAT / supplier), once, and linked to the asset register, after your Yes. It was in the register only.
- Import from PDF: a document of another year than the one open is marked.
- Narrow window: the four buttons of the payroll form stay side by side, a name stays beside its box, and the page becomes narrow with the window.

## Version 2.9.166

- Journal Voucher: when several accounts start with the number typed, Enter opens the account search with that number. It did nothing.
- Law Update: the window says which month of transport is not entered; the button was red without a reason in the window.
- Name search: type a customer, supplier or account name and press Enter. If it is not in the list, the program asks and creates it there (sales invoice, purchase, payment and receipt, account search).
- Payroll: an employee can have a salary in two currencies, a part in USD and a part in LBP. Tax and NSSF are on both parts together; each part is paid in its currency.
- Narrow window: rows of buttons, the payroll form, the NSSF and MOF forms and the asset accounts continue on a second line instead of being cut on the right.
- Law Update: the average gasoline price of a month is for the transport of the same month.

## Version 2.9.165

- Law Update, on the first line of both programs. Green: nothing waits. Red with a number: a law in force is not in the payroll settings, a law is new, or the transport of a finished month is not entered.
- Alert: once a day the program reads the list of laws in the background and tells each new law once for each company. With Yes the administrator puts the figures in the Tax & NSSF settings from their date; saved payrolls do not change. Without internet nothing is shown.
- The list has the laws somebody checked and added to docs/law_updates.json; the program does not read the Official Gazette by itself. Nanza Payroll shows the salary laws only (it listed VAT too).
- Decree 4021 (transport, from 22-10-2026): the new daily amount is used at once in the payroll; it needed the program to be closed. An amount of transport typed by the user is not replaced any more when the days are entered.
- After Save Payroll the figures stay and the line says "saved"; it asked to calculate again.
- The laws were checked again on 29-12-2026 (NSSF, payroll, tax on salaries, VAT, other taxes) and nine were added to the list: Law 93/2026 maternity and paternity leave, fines reduced until 30-12-2026, 1.5% at the customs, NSSF paid in Fresh only, taxes payable in USD or EUR, Law 46/2026 deadlines, Decree 3402 schooling, one month to file the VAT, tax on non-residents. They change no figure of the program.
- Leave: Maternity leave and Paternity leave (at most 10 days). They are not taken from the annual leave.
- Withholding Tax (Quarterly VAT page): the tax on what is paid to non-residents (8.5% on services, 3.4% on materials and equipment) and on dividends (10%). The rate can be changed for a tax treaty, and the company can pay the tax itself. Each line is one journal voucher; Save, Edit and Delete; the list shows the last day to pay for each quarter, with Excel and PDF. It is a working list, not an official form; the payment of the tax is entered as any other payment.

## Version 2.9.164

- Save, Edit and Delete only. What is saved is in the books at once; the words Posted, Review and Draft are gone from the screens (Saved / Not saved). A payroll, the Monthly Payroll Sheet and a sales import from Excel had a second step to enter the General Journal: Save does both now, or nothing. "Save Selected" (Uploaded Data) is for invoices that are not saved yet: a copy, a quotation. Approval by another user stays where a company switched it on.
- Lock Period, on the first line of the program (administrator): choose the last day of a month or quarter; nothing dated in it can be saved, edited or deleted, in invoices, receipts, payments, expenses, journal vouchers and payroll. The button shows up to when the books are locked. Nanza Payroll has it too.
- The first Save of a receipt or payment after opening a company took some seconds: it prepared every page that was not opened yet. It does not any more.
- Family allowances of Decree 4506 (spouse 3,000,000, child 1,600,000, at most 11,000,000) from 01-01-2027 also in the companies made before: they kept the amounts of 2026 for January 2027. The ceilings do not change. A company with its own amounts keeps them.
- Pillow has no corrected version of its ImageMath part yet (CVE-2026-137940); Nanza never used it, and it is not packed in the two programs any more.
- Two decimals everywhere, in USD and in LBP, and no other rounding: an expense kept 1,234.5678 and the USD equivalent of a journal voucher a third decimal that no report shows; the CFO reports and the preview of the closing showed LBP without decimals. The equivalents of a voucher balance to the cent in LBP and in USD. The official forms of the Ministry of Finance and the NSSF keep whole pounds, and the salary tax and the VAT payable stay rounded up to LBP 10,000. Entries saved before are not changed.
- Payment & Receipt: a line opened from the list shows its form (the page stayed on the list); "Allocated ... of ..." follows the amount while it is typed; Amount stays readable in a narrow window. Employees: the base salary with separators and cents.

## Version 2.9.163

- An amount opened to be edited kept only 6 digits: 12,345.67 opened as 12345.7, 154,321.98 as 154322, LBP 1,234,567 as 1.23457e+06, and Save wrote it. Corrected for receipts and payments (amount, bank commission, exchange difference), sales invoice lines (quantity, unit price) and invoice discount, item sales price and reorder level, and the overhead of a recipe, in every currency.
- Payment & Receipt: a Save or a Delete with something in the Search box left only that line in the list until the company was opened again.
- A new date (or supplier, or currency) on an uploaded invoice marked paid made a second payment from 531 when it was already paid by a payment voucher. A payment is made only when the payment itself is changed.
- Duplicate (Uploaded Data) opens the copy to be corrected; it is a draft, in no report, until Save. It was posted at once with the same amount. The copy keeps the part without VAT.
- Payment & Receipt asks before it saves a second receipt or payment of the same party, date, currency and amount.
- A draft invoice saved as "posted" in the invoice editor showed Posted while its entry stayed a draft: it was in no report. The payment of a draft, on the contrary, was in the books already. Both follow the invoice now. Books Health Check lists the invoices left that way; open and save them to correct it.
- An invoice of LBP 1,000 billion or more did not open (amount in words). Currencies without words of their own (GBP, CHF...) were written "US Dollars".
- CFO Summary, 12-Month Forecast and Projection show the cents of USD and EUR.
- Quarterly VAT > Check with the Books: a quarter closed by a journal voucher (VAT accounts to 4425) was reported as different from the books.
- Year-End Check: cash below zero on a day of the year is said, with the lowest day; fixed assets in the accounts and none in the asset register are said (it answered "every month of the year is posted").

## Version 2.9.162

- Owner decision of 28 December 2026: nothing is reversed or void any more. Refresh Opening, Delete Closing & Reopen, the VAT settlement and the stock variation delete the old voucher and make it again. Automatic DOE has Delete & Redo. This replaces the decisions of 25 October 2026 (F1) and Audit F-02.
- Delete is a real delete for invoices, purchases, credit notes, receipts and payments: the document goes with its entries, stock, allocations and exchange differences, and no report shows it. Editing a receipt / payment keeps its number; editing an invoice leaves no opposite entry. The Cancel Invoice and Cancel Purchase buttons are gone: Delete does it. A quotation, an order or a customs case whose invoice is deleted is open again.
- A depreciation or a disposal voucher can be deleted: its month, or the asset, is open again in the register.
- Books Health Check > Delete Void Documents lists what earlier versions left void, cancelled or reversed, makes a safety backup and deletes it. A closed year, a locked period and a saved VAT quarter that the document still moves keep it, with the reason.
- A document saved with a date of another year (17-12-2028 in the file of 2025) can be deleted; it was refused.
- An ordinary receipt or payment is in no VAT return, so a saved VAT quarter no longer stops its delete; a closed year or a locked period does.
- Only the administrator deletes a posted invoice, receipt, payment or voucher. The audit log keeps a copy. A deleted number leaves a gap until it is used again.
- Refresh Opening and Delete Closing & Reopen left a difference in LBP (or USD), because the reversal was converted at the rate of its own day. The difference goes with the old vouchers.
- A difference that is left in USD only (an LBP invoice paid at another rate) goes to the new year with the opening; it was lost.
- Cancelling a salary payment uses the rate of the payment.
- Books Health Check shows every cancelled voucher that left one ("Cancelled vouchers leave nothing").
- Closing a year again after it was reopened, or after its opening was refreshed, stopped with "FOREIGN KEY constraint failed". It works now.
- Payroll Reports: on a screen with large text every button had a line of its own; the row keeps its width now. A payroll page opens from its top, not where the page before was. Nanza Payroll says "Approve this payroll?" and no longer speaks of the General Journal.
- Books Health Check: a Q1 VAT return that begins with a credit of the year before was reported as "changed after the VAT return was saved" although nothing had changed.
- AI Accountant: the VAT of a year now begins with the credit of the year before, as in Quarterly VAT.

## Version 2.9.161

- An item keeps the supplier of its last purchase in the new year: the supplier was empty after the closing when it was not typed on the item itself.
- Books Health Check and the dashboard say when fixed assets of the year before are not in the open year. Before 2.9.160 a year closed with a month of depreciation missing opened the next one without its assets, and nothing said it.

## Version 2.9.160

- Two years open at the same time (the new year opened before the old one is closed): each year numbered its new customers, suppliers, items and employees alone, so two different ones could have the same number. Closing or refreshing the opening then opened the balance of one customer on another, added the stock of an item to another item, and gave the end-of-service contributions of an employee to another. Now a new record takes a number that no year of the company uses, and the closing matches records by what they are. When two old records have the same number, the one of the old year gets a new number in the new year and a message says it.
- An opening made by an earlier version on the wrong customer is shown as a difference with the year before when the year is opened, and Refresh Opening corrects it. Items whose movements were already merged stay as they are and need a check by hand.
- Customers, suppliers, employees, departments, projects, exchange rates and fixed assets added to the old year after the new one was opened are brought to the new year at the closing. An asset whose depreciation is not complete is not brought, and a message says it.
- An item keeps its own supplier in the new year.
- Payroll Entry opens on a date of the open year.

## Version 2.9.159

- Journal Voucher: the lines take the exchange rate of the voucher's date. They were made with the rate of the date shown first and kept it when another date was typed, so the LBP (or USD) column of a voucher dated in a period with another rate was wrong; the voucher's own currency was right. The due date of the lines follows too. A rate or due date typed by hand is kept, and a duplicated voucher takes the rate of its new date. Saved vouchers are not changed.
- Payment & Receipt: Auto Allocate (oldest first) and the list of open invoices go by invoice date, not by order of entry.
- Purchases: an item code that does not exist is said once, the cell is emptied and the name comes next.
- List fields (Method, Currency...) keep their value in view while they have the focus.
- Lists waiting for a refresh (Inventory after a purchase...) are always refreshed when their page is opened.
- Accounts with a point in their number (6512.5, 2825.1...) can be chosen in every account field and in the F2 search. They were left out, so most depreciation accounts of the Lebanese chart could not be used.
- After closing or reopening a year, the General Journal and the reports open on the open year.
- General Journal: one Debit and Credit total for each currency. USD and LBP were added together.
- An empty Trial Balance says when the opening vouchers are left out.
- Books Health Check has a new line: vouchers at another exchange rate than the one saved for their date. It reads only.
- Payroll Entry shows the period date as DD-MM-YYYY, and the employee window shows its right column in full.

## Version 2.9.158

The NSSF contributions due are posted to 4311 (Social Security - Payable Dues). They were posted to 4431, which the Lebanese chart names "Income Tax on Net Operating Profits". The owner decided it on 28-12-2026. An account you chose yourself is kept, and saved entries are not changed: Payroll > Tax & NSSF Settings has a button that shows the old balance and moves it with one voucher. Two assertions of `test_final_features` changed from 4431 to 4311 for this reason.

See `docs/CHANGES_20261228_nssf_4311.md`.

## Version 2.9.157

A PDF read with certainty fills the entry directly, without the check window. Electricity, water, telephone, internet and gasoline bills are saved without VAT recovery (Law 40, Article 30, from 10-02-2026). Electricité du Liban and OGERO bills are read. An exchange rate entered upside down is read the right way, and a one-page scan is read faster.

**Payroll**: the salary tax is cumulative over the year (employer guide of the Ministry of Finance); a saved month can be corrected, deleted or added late. **VAT**: utilities by voucher, exempt use, supplier credit notes and deleted invoices of a saved quarter are right. **Custom reports**: period, accounts, filters, grouping, sorting, subtotals and comparison, saved under a name. **AI Accountant**: English, French, Arabic and Lebanese, names and periods in the question, and "I do not know" when the books do not hold the answer. **Reader**: turned pages, Arabic letterheads, and the account you corrected is used for the supplier's next bill. **Nanza Payroll** is a second program with its own installer and data; it has no accounting. Some older tests were changed because a rule changed; the reasons are in the change notes.

See `docs/CHANGES_20261227_lebanese_bills.md`.

## Version 2.9.156

The supplier's MOF number is read from the invoice. A supplier that does not exist is created by Save with its MOF number; one that exists is found by that number, even when its name is printed another way. More item rows are read. A closed document comes back with the strip at the edge of the screen. The kind of expense is decided by the item lines, not by words every invoice prints.

See `docs/CHANGES_20261227_supplier_mof.md`.

## Version 2.9.155

The PDF or photo of an entry is shown beside it (purchases, expenses, sales invoices, journal vouchers, General Journal), before Save too. Documents can be attached to a Journal Voucher, and a paper clip marks the entries that have one. Supplier invoices are read better: the LBP column is no longer taken for the USD amounts, the VAT registration number for the VAT, or the buyer for the supplier.

See `docs/CHANGES_20261227_documents_reader.md`.

## Version 2.9.154

The quarterly VAT return reads the sales, purchases and expenses entered as journal vouchers. Decree 4506 (family allowances 2027) and Decree 4021 (transport by the price of gasoline) are in Law Update. See `docs/CHANGES_20261227_vat_vouchers_laws.md`.

## Version 2.9.153

A company with a closed year opens after an update again, with its CFO reports. The type of every account follows the Lebanese chart: only class 6 is an expense and class 7 an income (fixed assets could stand in the Profit & Loss). See `docs/CHANGES_20261227_closed_year_account_types.md`.

## Version 2.9.152

Sales and purchases entered as journal vouchers count in the dashboard cards, Top Clients & Suppliers, Business Reports > Top Clients / Top Suppliers and the AI Accountant (they counted invoices only: a company that books its sales by voucher saw Sales 0.00). When the profit card and the profit of the chart are not the same amount, the reason is written beside the charts. See `docs/CHANGES_20261227_voucher_sales.md`.

## Version 2.9.151

Requests of 23 December 2026. **Financial Reports** are arranged in six groups (Overview, Financial Statements, Budget & Projection, Cash Flow, Clients & Suppliers, Analysis); every earlier report is kept. A report made of several tables shows one table at a time with its own columns and fixed titles. New: CFO Summary, Budget Performance (month, year to date and full-year forecast against the budget), Cash Flow Statement by month tied to the ledger balance, 12-Month Forecast with planned payments and three scenarios, Top Clients & Suppliers with HT + VAT = Total in USD and in LBP. The Financial Statements have their own page.

**Closings**: the accounts are chosen once (Closing accounts), then Close VAT of the Quarter saves the return and posts its voucher. Closing a year closes its open VAT quarters, the stock variation, 6 & 7 and makes the opening. An opening that no longer agrees with the year before is found when the year is opened. **Bank reconciliation** matches by itself after the import and learns where to book the lines of the bank. **Help** has a search box that opens the screen.

See `docs/CHANGES_20261223_reports_closings.md`.

## Version 2.9.150

Owner decisions of 22 December 2026. **Save, Edit, Delete - no Post / Unpost.** Save on the Journal Voucher posts a new voucher or a draft and corrects a posted one in place; it stays posted and the audit log keeps what it was. The administrator deletes a voucher, an invoice or a receipt / payment for good with one question: the document goes with its entries, and the audit log keeps a full copy (this replaces, for the administrator, the rule of 25 October 2026). A closed year, a locked period and a closed VAT quarter refuse both. Matched bank lines, allocated payments, fixed assets, salary payments and taxable advances still protect their documents. A deleted number leaves a gap in the numbering.

Trial Balance and Statement of Account measure every row, so no amount runs into the next column. Journal Voucher: a marked cell moves with the arrows, the account search returns to its line, and the LBP / USD values can be typed by line currency. Unposted Entries lists what is in no report yet. Sales and Purchases have a compact header, a larger items table, the amount paid and balance due beside the total, and show account names without their numbers. The Inventory item form no longer resizes the page without end (it could freeze the program). Details: `docs/CHANGES_20261222_voucher_reports.md`. Includes the audit corrections approved on 18 and 21 December 2026 (`audit/PULL_REQUEST.md`).

Every report shows the new figures as soon as it is opened after a save. Dashboard on the posted ledger; Financial Reports in four groups; the AI Accountant answers everyday questions in English, French, Arabic and Arabizi with the table behind each answer. A built-in offline reader for photos and handwritten Latin figures; doubtful figures and handwritten Arabic digits are left for the user. Details, tests and limits: `docs/CHANGES_20261222_voucher_reports.md`.

## Version 2.9.149

The Trial Balance Show screen uses the same column order as its print preview, with USD and LBP labels visible on the amount columns and the account drill-down available.

## Version 2.9.148

The period Trial Balance prints the company and report dates at the top of each page, followed by account number, currency, description, USD debit, credit and split balance, and LBP debit, credit and net balance on the same page. Trial Balance dates must fall within the year being viewed.

## Version 2.9.147

The Journal Voucher screen groups voucher actions and line editing separately. Administrators can unpost an eligible general voucher, edit and repost it, or correct its posting date. Unposting removes its lines from posted balances and records the original entry in the audit log. New posting dates must fall in the selected fiscal year.

The Trial Balance defaults to debit, credit and net balance in LBP and USD for the selected dates. Carry-forward balances and opening vouchers are separate options. The print preview uses the selected period and currencies.

## Version 2.9.143 — account printing and fixed-total invoice editing

Includes the approved FX/VAT and Classic2.9.142 candidate below, plus the1December account-print and invoice-editor fixes. The next unique number distinguishes this delivery from2.9.142 development packages. See `docs/RELEASE_2.9.143.md` for the tested scope; installation/build evidence remains distinct from sole-ledger acceptance.

First-visit navigation resets the page before returning control, rather than scheduling a delayed reset that can undo the accountant's first scroll. Existing pages keep their scroll position on return. Release checks retain their original code-health thresholds.

## Version 2.9.142 — approved FX book cents and final-acceptance candidate

- Trial Balance and Statement of Account print USD/LBP groups together on one A4 landscape width, with measured monetary columns, wrapped descriptions and intact totals. Short reports fit one page; long statements retain every transaction with repeated currency/account headers. Excel print setup fits one page across.
- Purchases has a direct Accounts action for an open uploaded invoice. The existing invoice editor shows full wrapped account number/name labels, keeps the original invoice total fixed, displays any allocation difference and blocks a mismatched save. No automatic balancing account is introduced.
- Owner approval27November2026: new foreign documents keep HALF_UP cent book equivalents in the existing journal columns. Native amounts and historical posted lines remain unchanged. Explicit zero-native rounding lines use the existing exchange gain/loss accounts and reverse with their document.
- Allocation FX uses rounded carrying values and cumulative proportional shares; the final allocation receives the remaining cents. Repeated allocations append only changed valuations. Connected settlements are recalculated on reallocation; period locks remain enforced.
- The approved100.15EUR example at1.10, settled50.08+50.07 at1.20, records110.17/60.10/60.08USD, gain10.01 and zero party balance. Historical residuals require a separately reviewed correction; no bulk rewrite or zeroing is performed.
- VAT specimen row165 was transposed as156 in the preparation schedule; corrected against the official Ministry Q1-2 specimen/guide. Bassam confirmed Q1/Q2 2026 use and110 base100/VAT11 with net Q2 base200/VAT22. This approval does not cover every statutory classification or a different taxpayer/form period.
- This replaces the unpublished2.9.141 candidate. Installer acceptance and accounting close results are recorded separately; build success is not sole-ledger approval. No schema change or new program module.

## Version 2.9.141 — Classic release candidate

- The two palette-consistency regression expectations now use the owner-requested Classic navy/gold values; their consistency checks remain intact.
- Classic is the default desktop presentation: navy `#0A1931`, restrained gold `#D4A017`, compact titles and tabs, aligned document fields, expanding tables and fixed totals. Existing navigation preferences, shortcuts and bilingual company data are preserved.
- Sales and Purchases include the verified pilot layout fixes. Purchase payment fields share a row; the warehouse selector remains a default for all invoice lines. English Save remains English after reset/reopen.
- Dashboard HTTP calculations run with a frozen company/year client in the existing background-worker framework. Loading is explicit; stale company results cannot replace the current view, and export waits for the displayed figures.
- Includes reviewed pilot fixes for atomic payroll/onboarding updates, explicit taxable customer advances, report inverse-rate precision, expense classification portions and Arabic report output. Two invoice-identity indexes and two VAT-advance tables were separately owner-approved. No new schema or accounting-policy decision is introduced in this release.
- **Release gates remain open:** fractional EUR carrying/FX differences require the accountant's retained-policy decision; professional VAT-form mapping, actual Windows 100%/125% acceptance and a matching installer must be verified. A green CI run alone is not sole-ledger approval. See `docs/RELEASE_2.9.141.md` for actual scope and acceptance evidence.

## Version 2.9.140

Working-branch verification (26 November): the two owner-approved invoice-identity indexes retain the existing Python number/subtype/supplier matching rule. New-company opening import now rolls back every account, invoice and stock write when any step fails; a synthetic interruption and successful retry cover this. Expense account suggestions target the no-VAT account when that is the only entered amount. The income-tax addback report identifies both accounts of a split expense without changing its before-VAT total and excludes unposted expenses. No rate, accounting policy, historical entry or version number is changed.

Taxable advances (owner-approved additive schema, working branch): a new explicit receipt option recognises VAT included in the gross advance. Linked, dated applications append VAT settlements; repeated saves are inert. The owner-approved100+11 inQ1 / final300+33 inQ2 scenario gives11/22, with box110 separating base from VAT and the final invoice net in100. Generic historical receipts are unchanged. This first implementation requires book-currency advances; foreign-currency taxable advances are explicitly rejected for review. Allocation-only edits keep receipt identity. Financial corrections require reversal and a new receipt. Admin reversal preserves allocations for historical ageing. Drafts are excluded; VAT/book locks still apply. The form mapping is owner configuration, not a new legal certification.

Receipt creation and supplied allocations now share one transaction, and the screen supplies its assigned number so a retry cannot silently create a second numbered receipt. Direct manual-invoice input also applies a supplied line-discount percentage when no net subtotal is provided; screen-calculated net amounts are not discounted twice. Synthetic reference and crash-recovery tests exercise these paths. Volume tools use normal application stores, preserve validations, and distinguish generated input plans from actual saved documents.

Volume-test follow-up (26 November, working branch): Sales now sizes the document notebook to its selected page instead of reserving the tallest hidden tab. On the same 1366×768 Tk-runtime fixture Add Line moved from y=364 to y=309, with five populated rows still visible. Purchase payment amount is editable under More (blank means full); partial amounts survive save/reopen and cannot exceed the invoice total. The warehouse selector is explicitly labelled as applying to all lines, matching the existing purchase-screen behavior. The synthetic workload completed80,000 sales invoices,80,000 receipts,25,000 purchases and25,000 payments through normal stores:314,998 item lines,157,500 allocations,244,985 journals and611,636 journal lines. SQLite integrity and native entry balance checks pass. The explicit taxable-advance gate now gives the approved11/22. This is not sole-ledger certification: fractional foreign-currency carrying differences remain open, with the owner retaining the existing policy pending the accountant's decision; report, output and Windows-scale limits are recorded separately.

26 November layout follow-up: Sales field captions use compact 8pt labels with 9pt inputs; document type remains available in More. The daily fields fit three aligned rows and the header has enough height to show them before the expanding item table. Purchases totals use five aligned columns with captions above amounts, avoiding a separate wrapped final-total row in Arabic. Existing monetary variables, account controls and save callbacks remain connected. Runtime checks and screenshots are recorded separately from Windows OS-scale acceptance.

Pilot delivery follow-up: Purchases keeps its daily fields above the larger item table; posting-account details, secondary PDF tools and amount overrides remain available under More. Upload PDF stays directly accessible. Sales discount overrides move to More, and both live totals use a clear gold final-total box. Five populated rows remain visible in the tested 1366×768 English/Arabic Tk-scale configurations. OS scaling is recorded separately. CI exposed stale menu/toolbar callbacks during language rebuilding; callbacks now tolerate an omitted event, and obsolete notebooks cannot select pages in their replacement. Tests explicitly select their intended language instead of inheriting the previous UI test's persisted setting. Installer OCR dependency installation retries the same pinned package on transient feed failure; no OCR fallback or rate/version change is implied.

The pilot layout matrix needs a desktop large enough to host its requested 1366×768 client window. CI now explicitly uses a 1920×1080 desktop (Windows display resolution and Linux Xvfb), and verifies the Windows dimensions before testing. The original hosted 1024px desktop clamped requests to 1028×749; failures on that smaller viewport are retained as evidence, not accepted as a 1366×768 result. No row-count assertion was weakened.

The same investigation reproduced a real narrow-width Purchase header overflow: in a three-pair layout, unspanned account selectors required more width than the short fields used to choose the column count. The layout now includes those widths before selecting its columns. English/Arabic 1028px regression checks and the five-line 1366px save/reopen matrix pass.

Owner confirmation (25 November 2026): the third fractional digit rounds the second (HALF_UP); journal lines must balance exactly after that rounding. Existing code already implements this. Three obsolete strict expected-failure cases were updated to the approved expectation; their historical function names remain unchanged. No rounding plug or stored-document rewrite was added.

Update Rules is available from Payroll, VAT and Settings. Its review centre links to official MoF/NSSF sources and the existing effective-period/settings editors. It clearly states that no automatic legal feed is configured. It does not claim to fetch/apply the latest law, replace historical periods or recalculate posted payroll. Applying a new statutory package still requires a sourced, effective-dated review. Other accounting policies remain in Accounting Settings.

Pilot closure (working branch, version unchanged): Purchase amount overrides are available under More; PDF/OCR tools scroll with the header, leaving the live totals and Save fixed. The header reserves room for at least four item rows. VAT Treatment is also available with the main header fields. Regression coverage exercises five-line entry, fifth-line quantity editing, save/reopen, and English/Arabic laptop layouts. Tk scaling tests do not change Windows display scaling.

Native General Ledger also follows realized-FX line currencies and zero-native adjustments consistently with Trial Balance; the General Journal retains the original balanced voucher representation. Regression coverage checks customer/supplier gain/loss, currency filters, repeat allocation and reversal.

Further pilot fixes on the same working branch: Sales uses compact document tabs, an expanding line table and fixed totals. Saving commits the active line editor before posting. English save captions remain English after reset/reopen; language switching protects unsaved lines and restores a saved invoice. Dashboard excludes draft invoices and signs credit notes; expenses, profit and party balances reconcile to posted native-currency ledgers when the full schema is available. Board captions and review settings follow the selected language. No statutory VAT advance policy, schema, version or posted historical entries were changed. Windows 100%/125% OS-scale acceptance and professional VAT declaration sign-off remain separate open checks; automated Tk scale checks are not equivalent to changing OS display scaling.

Audit repair (24–25 November 2026; version kept at the owner's request):
- Payroll rule reload/save is atomic, preserves earlier history, and records the prior settings; no statutory rates changed.
- Owner-approved allocation-linked realized FX journals use configured gain/loss accounts; repeat allocation and reversal preserve balanced, auditable entries and zero native party adjustment.
- Manual invoice and purchase calculations use explicit HALF_UP cents without early unit-price rounding. Historical posted documents are not rewritten.
- Historical ageing ignores allocations to invoices after the report date and exposes recorded unallocated advances before FIFO presentation.
- Logout revokes the selected server session; allocation choices exclude drafts; payment refresh/status and replacement-number feedback are clearer.
- Sales totals now match the Purchases summary, stay visible while scrolling, and retain currency and amount in words. Purchase actions/totals and statement result controls remain accessible.
- Settings opens stored rates lazily instead of refreshing online while navigating; long invoice returns are aggregated once. No database schema change.
- The DOE UI test now supplies synthetic historical rates explicitly instead of depending on the removed incidental online refresh. No DOE accounting rule changed.
- OCR implausible dates require correction; general Arabic OCR accuracy and unreviewed official VAT advance fields remain limitations. A unified statutory-update channel needs a separately approved, sourced rule package.

- Purchase Invoice shows more item rows while keeping totals visible.
- Sales Quotations support item search and conversion to a linked invoice draft.
- Purchase and Sales tab switching repaints fewer controls. Windows installer validation is pending.

## Version 2.9.139 (speed and freeze safeguards; no new features)

Technical validation and known limits: `docs/RELEASE_2.9.139.md`.

- **Menu navigation:** Lazy first-load design formatting and hidden-tab checks are scoped to the newly opened page instead of traversing previously opened pages.
- **Freeze prevention:** Unknown optional UI attribute probes no longer automatically build all remaining screens. Existing recognized lazy widgets continue loading.
- **Invoice list:** When there are invoices, displayed equivalents use saved FX rates without triggering synchronous internet synchronization; an empty list avoids the rate query. This does not change posting or valuation rules. Missing stored rates must not be invented.
- **Tables:** Treeview auto-width calculations reuse sampled row values and repeated text measurements rather than measuring the same contents repeatedly.
- **Tests:** Includes menu/permissions, cached rates, window fit and lazy-page regressions. Complete Windows and Linux tests passed on the speed source revision `a74b3280`; release-build verification for 2.9.139 must still pass before release.
- No accounting, VAT, posting, database-schema, licence or password rules changed.

## Version 2.9.138 (invoice and payment screens for 14-inch laptops, faster invoice opening)

Details and validation: `docs/RELEASE_2.9.138.md`.

- **Purchase Invoice:** Find, Import Excel and Excel Template on one line; labels beside their fields like the Sales Invoice; rarely used fields under **More**.
- **Sales Invoice / Payment & Receipt:** Department, Project and income-exempt moved out of the main grid (Posting accounts / More); one search box on Payment & Receipt; tables fit their width without a sideways scroll bar when they can.
- **Faster:** opening an invoice reads only that invoice (it read every invoice before); two read indexes added (`idx_invoices_party_status_date`, `idx_journal_lines_entry_account_amounts`), created on start.
- **Check:** a test builds the three screens at 1920x1040 with Windows 150% scaling (Tk 2.0) and fails if a label is cut or a control runs past the window; it runs on the Windows CI.
- No schema column, VAT, rounding or posting rule changed.

## Version 2.9.137 (posted invoices voided, exact report totals, certified reports)

Details and validation: `docs/RELEASE_2.9.137.md`; owner decision: `docs/decisions/F1_invoice_void.md`.

- **Invoices (F1, owner decision):** a posted sales / purchase invoice is never removed. An administrator *voids* it (reason required): the invoice, its number and its original entry stay, a linked reversing entry dated on the void date and the stock reversal are posted. Refused when its VAT return is saved, the period is closed or the books are locked. Drafts are deleted as before. Multi-select in the invoice list asks one reason.
- **Reports keep void invoices consistent:** trial balance, financial statements, ledger reports, AI accountant and Books Health Check include the original and its reversal (they net to zero); VAT return / ledger, open documents, ageing and duplicate checks leave a void invoice out.
- **Exact amounts (F4):** report totals are summed in Decimal (`DSUM_EXACT`), so very large LBP amounts keep their cents.
- **Custom report builder (G3):** filters bound as parameters, totals equal the trial balance per account and currency, voided payments reconcile.
- **Company / year isolation (F7):** HTTP tests prove a user of company A cannot read or write company B.
- **Payment reversals** copy every multi-currency column of the original lines.
- **Screens:** compact purchase and payment forms; the Purchases & Expenses page no longer fails to open (2.9.137 fix).
- Schema: `invoices` gets `voided_at`, `voided_by`, `void_reason`, added on start; existing data is kept. No VAT, rounding or other posting rule changed.

## Version 2.9.136 (posted receipts / payments never deleted, screens that fit, Phase 1 checks)

Details and validation: `docs/RELEASE_2.9.136.md`; owner decision: `docs/decisions/F1_payment_void.md`.

- **Receipts / payments (F1, owner decision):** a posted receipt / payment is never removed. An administrator *voids* it (reason required, open period only): the record, its number and its journal entry stay, it leaves the statement of account, ageing and open allocations, and the audit log keeps every line. Other users correct it by *editing*: the original is reversed (`REV-<number>`, dated on the edit date) and a new document with a new number is posted. Drafts are deleted as before. Books Health Check lists voided payments still in the ledger.
- **Screens:** the side menu shows a scroll bar when it is taller than the window; Branch / Department / Project drop-down arrow sits inside its box; the Due days field is no longer stretched; the PDF form review window fits 1280x720 screens. Includes the responsive layouts of PR #7.
- **Release check (F3):** a copy without git accepts only the documented `assets -> Assets` test link.
- **Screen check tool:** `python tools/run_ui_check.py` saves a picture of every screen (demo company, English and Arabic) in `ui_check_out/`.
- Schema: `payments` gets five columns (`voided_at`, `voided_by`, `void_reason`, `reversal_entry_number`, `replaced_by`), added on start; existing data is kept. Posted invoices keep the 2.9.132 rule. No VAT, rounding or other posting rule changed.

## Version 2.9.135 (responsive accounting screens and full-window dashboard)

Details and validation: `docs/RELEASE_2.9.135.md`.

- **Screen layouts:** compact Sales Invoice actions and responsive fields; Purchase Invoice header and account rows; clearer receipt/payment fields; compact Trial Balance and Statement of Account controls; separate Chart of Accounts and Create Account areas.
- **Customs Report:** grouped, responsive filters and clearer account/item selection while preserving its existing data and report behavior.
- **Complete Board Dashboard:** opens maximized and adapts to the available window size, with scrolling for longer content.
- **Reports and review controls:** financial report layouts can be saved per company, year, and user; audit exports include a clearly identified control sheet for reviewer follow-up.
- **OCR safety:** extracted purchase, expense, and sales values remain suggestions for review; OCR does not automatically save or post a transaction.
- **PDF dependency:** `pypdf` is updated to `6.21.2`, with a CI audit for declared dependencies.
- No accounting calculations, VAT rules, stored data, or database schema changed. OCR imports now require review and an explicit save before posting.

## Version 2.9.134 (duplicate guard, balance-sheet class 4, password hardening, not-taxable benefits, cleaner layouts)

Details, evidence and the pre-push checklist: `docs/RELEASE_2.9.134.md`; trial plan: `docs/TRIAL_PLAN.md`.

- **Duplicate invoices refused (D3):** same sales number, or same supplier + supplier invoice number; administrators can confirm an override. `duplicate_invoice_report` lists existing duplicates.
- **Balance sheet by type (D5):** class 4 accounts follow the balance sign. Stored types unchanged.
- **Passwords (D7):** new/changed passwords need 10 characters; scrypt N=2^17 (versioned, old hashes re-hashed at login); session tokens stored hashed.
- **Payroll additional payments:** not-taxable benefits (car, housing, health insurance, sickness aid) reported in the R6 not-taxable column; they enter neither tax nor NSSF base.
- **Layouts:** framed panels, grouped sections and wider account boxes on Sales Invoice, Purchases, Payment & Receipt, Payroll Entry; Financial Reports tab bar that never cuts tabs. The desktop was not run in the review environment: check on Windows before release.
- Not changed: D2 (owner rule H-03), D4 (owner rule H-02 / risk), D6, D8.

## Version 2.9.133 (trial-readiness review: output VAT type, exact P&L, trial pack)

Deep review before a trial installation (code read + executed on Linux/Python 3.13 without Tk; see `docs/TRIAL_PLAN.md`).

- **Output VAT is a liability (RPT-BS-001, owner-confirmed).** Account 4427 and its sub-accounts were typed `asset` in the Lebanese chart,
  so the account-type balance sheet showed the VAT payable as a negative asset (assets and liabilities both understated by the VAT
  payable). The seed and the KSA/UAE templates now type them `liability`; an existing file is corrected once at start-up
  (`app_settings.output_vat_liability_2933`, the number of accounts changed is written to the audit trail). No journal entry,
  amount or VAT return changes; only the account type. The formal IFRS statements (grouping by sign) were not affected.
- **Exact P&L (MONEY-FLOAT-001).** `profit_and_loss` and `profit_and_loss_converted` subtract exact Decimals (was 110.47999999999999
  for 110.48 in the golden ledger). Same stored values, no schema change.
- **Audit trail of an invoice delete.** `delete_invoice` now records every journal line it removes (as `mark_invoice_deleted` does
  since 2.9.132). Behaviour is unchanged: see "Decisions still open" in `docs/TRIAL_PLAN.md`.
- **Trial pack.** `tools/trial_simulation.py` posts a known scenario through the API and recomputes every figure independently
  (trial balance, VAT Q1, balance sheet, year close, backup); `docs/TRIAL_PLAN.md` has the acceptance checklist, expected figures,
  limits of this review and the open owner decisions. New tests: `tests/test_v2_9_133.py`.
- Tests changed on purpose (AI_RULES section 2): the strict `xfail` markers of RPT-BS-001 and MONEY-FLOAT-001 were removed because those
  defects are fixed; three tests that recorded the old behaviour now assert the corrected, independently derived values
  (`test_golden_balance_sheet_current_behavior_snapshot`, `test_measurement_pnl_float_subtraction_for_fractional_amounts`,
  `test_4427_read_only_diagnostic_on_synthetic_database`).
- Not changed (owner decisions D2-D4 still open, 34 documented `xfail` cases): posting tolerance / rounding line, duplicate invoice
  numbers, immutability of posted invoice-source entries and hard delete of posted invoices.

## Version 2.9.132 (phase 1 test: VAT, fixed assets, reports, IFRS)

Tested end to end on a synthetic company (Q1-Q4 2026, USD and LBP, test rate 89,500): 1036 tests, no regression
(the 72 environment-only failures of a computer without Tk / arabic-reshaper are unchanged). New tests: `tests/test_v2_9_132.py`.

- VAT: the ledger check no longer lists an exempt-use purchase as "not on the return"; the Art. 31 prorata is in whole LBP
  like the settlement and the credit carried forward; from 2026 the due date is the last day of the month after the quarter
  (Q2 31-07, Q3 31-10 - owner decision); the deduction ratio stays between 0 and 1.
- Fixed assets (IAS 16 / IAS 21): disposal / scrapping (Dr accumulated depreciation, Dr 6812 book value, Cr cost; the sale
  by a sales invoice to 7812 so its VAT is declared) with disposals in the rollforward; register against ledger check;
  reversing a depreciation or disposal voucher updates the register; depreciation and disposals use the purchase-date rate
  (IAS 21.23(b)). Schema: two added columns `fixed_assets.disposed_on`, `disposal_entry_id` (existing rows unchanged).
  Accounts 681, 6811, 6812, 78, 781, 7811, 7812 added to every chart template.
- Invoices: an Assets invoice needs a class 2 account (import / API, as the screen already required); a POSTED invoice
  whose total differs from subtotal + VAT by more than 1 is refused (no silent balancing on 6851.6); manual invoice
  amounts are kept as exact decimal text (was float; test_v2_9_93 updated: "111.00" instead of "111.0", same value).
- Financial statements (IAS 7.8 / 7.45): a cash or bank account with a credit balance stays a liability in the balance
  sheet but is part of cash and cash equivalents in the cash flow, with the reconciliation lines; a review point flags cash
  on hand with a credit balance.
- PDF layout (no figure changed): columns sized on the longest header word plus padding (a 10-column trial balance fits one
  band, amounts never break over two lines); a column with cents shows 2 decimals on every amount; one date line;
  negative amounts in brackets (1,234.00) in every report; the period of the P&L and cash flow on its own line;
  "Total expenses" in the P&L (IAS 1.102); the company name in the audit report header.
- Ageing (owner decision): receipts / payments not allocated to an invoice settle the oldest open invoices first (FIFO by
  due date); the net balance is unchanged; `fifo=False` keeps the earlier gross presentation (test_final_features updated).
- The saved VAT return snapshot keeps exact decimal text (was float).
- Not changed on purpose: the core report queries (trial balance, balance sheet, cash flow) still return float to the
  screens; DSUM adds exactly and a float keeps cents exact up to about 10^13 (LBP 10 trillion). Changing the type would
  touch every screen.

## Version 2.9.131 (merged audit fixes and AR/EN resources)

Merged CLEAN_FIXED onto the complete source. Installer/runtime versions match.
The invalid-date regression fixture now temporarily marks its corrupt entry posted:
posted reports deliberately exclude draft/rejected entries. Original assertions remain.
Translation resources are included in the Windows build; no legacy.yml is added.

### Local OCR and AI source update

Added `nanza/ocr/`: Falcon Arabic adapter, Paddle printed-text routing, English
TrOCR lines, Arabic handwriting preprocessing and an actual-image benchmark CLI.
Added local ExpenseClassifier learning, safe books chat and duplicate/high-VAT
flags while preserving the original AI functions. No payroll/VAT formulas changed.

The final light source package removes the large vision-model backend and its
extra utilities. Torch remains required for Falcon/TrOCR inference. See
[OCR_AI_SETUP.md](OCR_AI_SETUP.md) for one-time online setup and subsequent offline use.
Model weights are not included. Recognition accuracy, speed and installed footprint
require measurement; 15 contract tests are not an OCR accuracy benchmark.

## What is implemented

- Double-entry journals, invoices, vendor bills, payments, credit notes, fiscal-year closing and locked periods.
- Lebanese chart of accounts, multicurrency reporting, historical exchange rates, AR/AP ageing and bank reconciliation.
- Lebanese payroll: effective-dated salary-tax/NSSF settings, allowances, retroactive pay, posting, payroll forms, EOS provision estimates, leave balances and PDF payslips.
- Lebanese VAT classifications, reverse-charge return calculations, partial recovery, filing worksheets and settlement controls.
- Inventory, fixed assets, commercial documents, management reports, budgets and executive dashboards.
- Local rule-based account suggestions, duplicate checks, invoice intake and optional OCR engines.
- Flutter companion source for approvals, expense capture and accountant queries.

## Install and run

Python 3.12 is the CI reference. Work from the repository root. Tk support is required for the desktop app.

```bash
python -m venv .venv
# Linux/macOS:
. .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run_desktop.py
# Separate terminal, if running a standalone server:
python run_server.py --help
python run_server.py
```

Standalone server defaults to loopback. For LAN access supply TLS certificate and key:

```bash
python run_server.py --host 0.0.0.0 --tls-cert /path/server.crt --tls-key /path/server.key
```

Use the generated initial admin password or configure `SABER_ADMIN_PASSWORD` securely. Never put credentials or company data in Git. The desktop starts its own private service; a standalone server is a separate deployment choice, not a requirement for every desktop session.

## Tests

Install development dependencies, then run the new APIs' focused suite:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/test_ocr.py tests/test_ai_accountant.py -v
```

Integration templates are in `templates/ocr_ai/`. These APIs do not install a new
OCR screen or automatically post bills. Existing attachment UI remains intact.


On a case-sensitive Linux filesystem create `assets` pointing to `Assets` once, then run:

```bash
ln -s Assets assets
python -m unittest discover -s tests -t . -p 'test_*.py'
# GUI verification on Linux with the required system packages:
xvfb-run -a python -m unittest discover -v -s tests -t . -p 'test_*.py'
```

CI definitions: `.github/workflows/tests.yml` and `build-windows-installer.yml`. Test results depend on system Tk/X display, optional OCR runtimes and installed dependencies. See the audit's validation log for the checks actually executed.

## Mobile companion

See `mobile/README.md`. The ZIP contains `lib/main.dart` and `pubspec.yaml`, not a complete verified Android/iOS release project. Platform scaffolding, signing, permission declarations and Flutter device testing are still required. No mobile release validation is implied.

## Architecture

| Path | Responsibility |
|---|---|
| `nanza/core/` | SQLite persistence, API service, approvals, company/year isolation |
| `nanza/accounting/` | Posting, inventory, assets, banking, commercial documents |
| `nanza/payroll/` | Lebanese payroll rules, forms and supporting calculations |
| `nanza/tax/` | Lebanese VAT return and tax review |
| `nanza/reports/` | Financial statements, analytic reports, forecasts and exports |
| `nanza/documents/` | OCR, invoice intake and evidence |
| `nanza/ai_accountant/` | Local query routing, suggestions and duplicate checks |
| `nanza/ui/` | Desktop UI |
| `nanza_delivery/*.py` | Runtime workbench/dashboard extensions imported by the active app |
| `tests/` | Regression tests |
| `Assets/` | Required fonts, logos and help; preserve exact case |

`nanza_paths.py` supports legacy flat module imports. Nested `nanza_delivery/nanza/` and `nanza/nanza_backup/` copies (moved to `archive/` on 21-12-2026, audit F-15) are historical/reference copies, not the canonical runtime implementation.

## Compliance and known limits

NANZA is Lebanon-oriented. No ZATCA Phase 2, UAE FAF, Saudi GOSI or other GCC statutory certification is claimed. Payroll rules are aids requiring category/date-specific review; EOS is an accounting estimate. Custom Reports supports constrained sales reports and versioned ledger definitions with grouping and filters; it is not a general formula/pivot designer. Mobile OCR queue processing is incomplete in this snapshot. See the [historical accounting engineering audit](docs/accountant-engineering-audit-2026-10-17.md) and [handwriting-reader validation notes](docs/handwriting-reader-work.md); both document earlier checkpoints and must be read with their dates and limitations.

Optional external OCR exists in `azure_reader.py`; do not describe all available OCR modes as permanently local. Enable external transfer only through the existing explicit opt-in flow. The proposed free AI path needs no paid API, but model downloads, compute and licenses still need review.

## Contributing and releases

Read `AI_RULES.md`. Preserve existing features and tests. New financial calculations require regression tests and reviewed legal rules. Use staged migrations, verified backups and reconciliation; never mass-rewrite posted transactions. Application version markers (installer.iss, app_runtime.APP_VERSION) are 2.9.142. Confirm a complete installer/device acceptance before deployment.

Historical version notes remain in `CHANGELOG_LEGACY.md`. The supplied source archive contained no project-wide LICENSE; obtain the owner's licensing terms before redistribution. Bundled third-party assets keep their own notices.

## Analytic audit and Arabic handwriting status

The [handwriting-reader work log](docs/handwriting-reader-work.md) records the
current OCR experiments and explicitly states that real-model accuracy is not
measured. No verified real handwritten invoice fixture is supplied in this checkout;
mocked-inference tests and handwriting-style fonts do not establish real handwriting
accuracy or real-model CER/WER.

## Pilot AI and OCR controls

The desktop AI Accountant uses the local validated query service without a paid API.
Its bilingual query entry point has a runtime regression covering the actual local
HTTP response. Expense account suggestions use the selected company chart and
require review; ambiguous inputs abstain. Optional model-backed OCR needs separately
configured weights. Printed invoice OCR success does not establish handwriting accuracy.

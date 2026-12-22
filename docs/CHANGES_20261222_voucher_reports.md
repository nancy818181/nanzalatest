# 22-12-2026 - Journal Voucher, account reports, unposted entries (on top of 2.9.149)

Part of version 2.9.150, with the audit corrections of 18 and 21-12-2026.

- **Trial Balance / Statement of Account**: a column was as wide as the first 30 rows needed, so larger amounts and bold totals further down were cut and ran into the next column. Every row is measured now, amounts are right-aligned, and the sideways scrollbar stays in the window. "-0" is shown as 0.
- **Journal Voucher layout**: figures are never cut; account and detail share the space left. LBP is shown with 2 decimals, and the totals widen for billions.
- **Cells**: one marked cell moves with the arrows. After an account search (F2, right-click or the list while typing) the same line and cell stay selected. Enter or typing edits, Tab goes on.
- **LBP / USD values**: on a USD line only Amount LBP can be changed, on a EUR (or other) line LBP and USD, on an LBP line only USD. The rate is worked out from the value typed. Empty the cell to return to the rate of the day. Saving asks first when the voucher balances in its currency but not in LBP / USD.
- **Unposted Entries** (Accounts & Statements, and a button on the Journal Voucher): everything saved but not posted, with its status and reason. Open, Delete, Print, Excel, PDF.
- **Save, Edit, Delete**: no Post / Unpost. Save posts a new voucher or a draft, and corrects a posted one in place (administrator). Delete removes a voucher, invoice or receipt / payment with its entries after one question. The audit log keeps the previous content. A closed year, a locked period and a closed VAT quarter refuse both.
- **Inventory**: the item form and its page resized each other without end at some window sizes. Fixed.
- **Sales and Purchases screens**: header in two short rows, larger items table, one row of totals with the discount typed where it is shown, and Amount Paid / Balance Due beside the total. Fields that showed twice are gone (Client Account, VAT use, second Discount); Cancel Purchase is under More. A Paid by Cash, Bank, Cheque or Card purchase fills Amount Paid with the total until another amount is typed.
- **Account name only** on Sales, Purchases, Cost on Purchase and the invoice account editor: the number is kept behind the name for saving and posting. Two accounts with the same name show their number in the list only. Accounting screens and reports keep the number.
- **Two decimals** for LBP on screens, PDF and Excel. The official CNSS / R6 / MoF forms keep whole pounds.
- **Speed**: after a save, the General Journal, Trial Balance, Statement and invoice list refresh when they are opened, not all at once. With 18,000 documents a voucher save went from 2.1 s to 0.3 s and a purchase save from 3.2 s to 0.4 s (test machine).
- **Arabic sales sheet**: the typing box opened over the wrong cell because the columns are mirrored. Fixed; the first columns are no longer pushed out of view.
- **Sales Margin and Turnover** (Inventory reports): sales are net of line and invoice discounts, in the inventory currency (an LBP or EUR invoice was added as if it were USD), less customer returns and voided invoices; goods sent back to a supplier are not sales; the warehouse filter works. An invoice with no exchange rate is listed apart, not counted.
- **Goods sold before they were received**: the next receipt corrects the cost of the goods sold. The stock left was valued too high or too low (5 left of 10 bought at 12 showed 14 each), and the ageing counted the missing quantity twice.
- **Warehouse filter** also applies to Summary, Reorder and Slow-moving; transfers show in the 3D analysis by warehouse; the summary counts items out of stock among those to reorder.
- **New fiscal year** keeps the brand, subcategory, supplier, location, VAT, sales account and customs group of each item.
- **Profit & Loss** says when the stock on hand is not in the books yet (Stock Variation not saved).
- **Sales**: a stock item on a new invoice sets the type to Goods and the account to Goods Sales (701) unless a type or an account was chosen. **Purchases**: Add Item Line opens the item cell.
- **PDF in Expenses**: the expense recognised in the document reaches the form. The review step replaced it with a comparison of account names and left it empty, and the account of the expense saved before stayed on the next PDF. New types: vehicle fuel, staff transport, entertainment, medical, cleaning, building charges, security, training, recruitment, municipal taxes, registration; known issuers (Ogero, EDL, Medco, DHL ...) count more than a word. The screen says what was recognised and why, or that it is not certain. Arabic documents stored in drawn order are read whole.
- **Journal Voucher**: Duplicate Line copies the selected line just below it, beside Insert Line and Duplicate (the whole voucher).
- **Post** is now **Save** on every button. Account names "General Expenses - 9 Digit", "VAT Receivable - 9 Digit" and "Expenses without VAT - 9 Digit" become "Purchases of Goods", "VAT Receivable" and "Purchases without VAT"; a name changed by the user stays.
- A EUR voucher keeps EUR when a USD customer / supplier is chosen (it could not be saved before).

No database schema or VAT mapping changed by these points. New requests: `GET /api/journal/unposted`, `POST /api/documents/delete-permanently`. Tests: `tests/test_voucher_cells_unposted.py`, `tests/test_permanent_delete.py`, `tests/test_invoice_screens_2_9_150.py`, `tests/test_inventory_accuracy_2_9_150.py`, `tests/test_expense_pdf_recognition_2_9_150.py`.

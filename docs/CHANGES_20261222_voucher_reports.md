# 22-12-2026 - Journal Voucher, account reports, unposted entries (on top of 2.9.149)

Part of version 2.9.150, with the audit corrections of 18 and 21-12-2026.

- **Trial Balance / Statement of Account**: a column was as wide as the first 30 rows needed, so larger amounts and bold totals further down were cut and ran into the next column. Every row is measured now, amounts are right-aligned, and the sideways scrollbar stays in the window. "-0" is shown as 0.
- **Journal Voucher layout**: figures are never cut; account and detail share the space left. LBP is shown with 2 decimals, and the totals widen for billions.
- **Cells**: one marked cell moves with the arrows. After an account search (F2, right-click or the list while typing) the same line and cell stay selected. Enter or typing edits, Tab goes on.
- **LBP / USD values**: on a USD line only Amount LBP can be changed, on a EUR (or other) line LBP and USD, on an LBP line only USD. The rate is worked out from the value typed. Empty the cell to return to the rate of the day. Saving asks first when the voucher balances in its currency but not in LBP / USD.
- **Unposted Entries** (Accounts & Statements, and a button on the Journal Voucher): everything saved but not posted, with its status and reason. Open, Delete, Print, Excel, PDF.
- **Save, Edit, Delete**: no Post / Unpost. Save posts a new voucher or a draft, and corrects a posted one in place (administrator). Delete removes a voucher, invoice or receipt / payment with its entries after one question. The audit log keeps the previous content. A closed year, a locked period and a closed VAT quarter refuse both.
- **Inventory**: the item form and its page resized each other without end at some window sizes. Fixed.
- A EUR voucher keeps EUR when a USD customer / supplier is chosen (it could not be saved before).

No database schema or VAT mapping changed by these points. New requests: `GET /api/journal/unposted`, `POST /api/documents/delete-permanently`. Tests: `tests/test_voucher_cells_unposted.py`, `tests/test_permanent_delete.py`.

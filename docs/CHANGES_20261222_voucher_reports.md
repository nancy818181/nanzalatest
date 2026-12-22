# 22-12-2026 - Journal Voucher, account reports, unposted entries (on top of 2.9.149)

The version number is not raised here: that is done once, when this branch is joined with the audit fixes of 21-12-2026.

- **Trial Balance / Statement of Account**: a column was as wide as the first 30 rows needed, so larger amounts and bold totals further down were cut and ran into the next column. Every row is measured now, amounts are right-aligned, and the sideways scrollbar stays in the window. "-0" is shown as 0.
- **Journal Voucher layout**: figures are never cut; account and detail share the space left. LBP is shown with 2 decimals, and the totals widen for billions.
- **Cells**: one marked cell moves with the arrows. After an account search (F2, right-click or the list while typing) the same line and cell stay selected. Enter or typing edits, Tab goes on.
- **LBP / USD values**: on a USD line only Amount LBP can be changed, on a EUR (or other) line LBP and USD, on an LBP line only USD. The rate is worked out from the value typed. Empty the cell to return to the rate of the day. Saving asks first when the voucher balances in its currency but not in LBP / USD.
- **Unposted Entries** (Accounts & Statements, and a button on the Journal Voucher): everything saved but not posted, with its status and reason. Open, Print, Excel, PDF.
- **Post Voucher**: a voucher saved after Duplicate stayed a draft with no way to post it. It can be posted from that list. The approval setting, open year and books lock are respected, and it is written to the audit log.
- A EUR voucher keeps EUR when a USD customer / supplier is chosen (it could not be saved before).

No database schema, VAT mapping or posting rule changed. New requests: `GET /api/journal/unposted`, `POST /api/journal/post-draft`. Tests: `tests/test_voucher_cells_unposted.py`.

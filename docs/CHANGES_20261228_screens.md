# 2.9.159

- Journal Voucher: the lines take the exchange rate of the voucher's date. They were made with the rate of the date shown first and kept it when another date was typed, so the LBP (or USD) column of a voucher dated in a period with another rate was wrong; the voucher's own currency was right. The due date of the lines follows too. A rate or due date typed by hand is kept, and a duplicated voucher takes the rate of its new date. Saved vouchers are not changed.
- Payment & Receipt: Auto Allocate (oldest first) and the list of open invoices go by invoice date, not by order of entry.
- Purchases: an item code that does not exist is said once, the cell is emptied and the name comes next.
- List fields (Method, Currency...) keep their value in view while they have the focus.
- Lists waiting for a refresh (Inventory after a purchase...) are always refreshed when their page is opened.

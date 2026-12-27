# 27-12-2026 - Sales and purchases by journal voucher (version 2.9.152)

- A voucher counts as a sale when it has an account 70 or 71, as a purchase when it has an account 60 (not the stock variation 605) or an expense / asset owed to a supplier. VAT is read from 4427 / the other 442 accounts.
- The client or supplier is the 411 / 401 account of the voucher. Several clients in one voucher share it by what each one owes. Without any, the line reads "Journal vouchers without a client / supplier": nobody is guessed.
- Opening vouchers, closing vouchers and the reversals of invoices never count, and an invoice is not counted twice.
- Receivables and Payables on the dashboard include the 411 / 401 accounts that have no customer / supplier card.
- Beside the charts: the difference between the profit card (entries of one currency, whatever their date) and the chart (every entry of the year), by cause, with the number of entries.
- Not changed: the ageing reports (the dashboard chart shows vouchers as one bar, "No invoice") and Sales Analysis by item still read invoices only, because a voucher has no due date or items.
- Layout: the figures of the dashboard always stay inside the window and refit when it is resized; the buttons of a padded bar are centred again (the padding was added twice).
- Clearer reports on screen (no report removed, no figure changed): Top Clients & Suppliers opens with one line for the clients and one for the suppliers (how many, total, the largest, the first three); the share is beside the name with a small bar; LBP without decimals; documents and VAT number are the last columns. In every table report a zero amount is a dash.

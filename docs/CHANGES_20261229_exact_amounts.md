# 2.9.163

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

Tests: `tests/test_exact_amounts_2_9_163.py`.

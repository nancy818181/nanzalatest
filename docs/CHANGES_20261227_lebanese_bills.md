# 2.9.157

- Upload PDF fills the entry directly when the PDF has its own text, nothing is missing and the amounts add up. The "Check the invoice reading" window stays for scans, photos, missing data and doubts. Nothing is posted before Save.
- VAT, Article 30 of Law 40 (Budget 2026), from 10-02-2026: electricity, water, telephone, internet and gasoline bills get the VAT use "Utilities" (no recovery). A bill typed by hand on one of these accounts is asked before Save. A courier, diesel and bottled water are not touched. The decree with the details was not found; the use can be changed on the entry. The rule is in Law Update.
- The VAT use chosen for one expense no longer stays for the next one.
- Electricité du Liban and OGERO bills: supplier, number, amounts, and the stamp duty without VAT. Item rows and the buyer's name are read better on scans.
- An exchange rate entered upside down (LBP to USD = 89,500) is read as 1 USD = 89,500 LBP. The second currency on the VAT page was wrong with such a rate.
- A one-page scan is read faster: the OCR passes run side by side, with the same text.

## Payroll and NSSF (28-12-2026)

- The salary tax is cumulative, as in the employer guide of the Ministry of Finance: each month calculates the tax of the year so far and takes off what was withheld. The twelve months give the tax of the year. The family deduction of a marriage or a birth counts from its day (it counted for the whole year).
- A saved month can be corrected, deleted or added late (Payroll Entry > Edit Selected / Delete Selected). The later months of the year are calculated again and the audit trail keeps what they were.
- The NSSF statement charges no wages to a branch the employee is not in. The payslip shows the allowances and the family allowance. The end-of-service provision no longer leaves out an employee. The family allowance of a salary in USD is a round amount in LBP.
- The AUDIT report has a new part: the tax of every employee calculated again on the year. When more was withheld than the year needs (a large commission in one month), it says so. How this is given back is a question for the tax adviser.

## VAT

- Utility bills entered by voucher are not deducted either. The VAT of a passenger car no longer shows a false difference with the books.
- An invoice deleted from a saved quarter is reversed in its own quarter. A voucher with VAT is refused in a saved quarter.
- A supplier credit note with exempt use took the VAT off twice. An expense with exempt use moves its VAT to the cost.

## Reading invoices

- Turned pages, Arabic letterheads, values printed beside their labels, a discount before the total, amounts side by side, prices in LBP.
- The account you correct on an expense is used for the next bill of the same supplier with the same words. It was remembered but not used when the words of the bill pointed to another account.
- "Devise: USD" on a French invoice is a currency. The invoice was taken for a quotation ("devis") and never entered directly.

## Custom reports

- One screen: type (sales, purchases, profit and loss, account movement, account balances), period (month, quarter, year), accounts (6, 4111, 601-609), branch, department, project, customer or supplier, grouping, sorting, subtotals, comparison with the previous period or the same period last year, currency. Saved under a name, reopened, exported to Excel and PDF with the totals.
- Accounts with a short number (531, 6263.4) are in the totals; only nine-digit accounts were. Invoices without item lines and invoice discounts are in the sales total.
- A previous year whose books are not in the program is shown empty with a note, never as zero.
- Arabic: a table that changed its number of columns stopped with an error.

## AI Accountant

- More words in English, French, Arabic and Lebanese; written dates, weeks, quarters by name, two periods compared.
- A customer or supplier named in the question is used ("sales of Client B" gave the sales of everybody). A name it does not know is said.
- One total in USD when there are several currencies, and the report where the same figures are. It says "I do not know" for a time that has not come, a year that is not open or a subject that is not in the books. It never changes the books.

## WhatsApp summary

- A past year opens on its last day; sales entered by voucher are counted; a button copies the text and opens WhatsApp. Nothing is sent by itself.

## Nanza Payroll

- A second program with its own installer (NanzaPayrollSetup.exe): employees, monthly payroll, payslips, end of service, leave, R5 / R6 / R10, NSSF. No accounting on its screens. It has its own data (folder NanzaPayroll), users, backups and licence, and never opens the data of Nanza Accounting. The Payroll page of Nanza Accounting stays as it is.

## Older tests that were changed, and why

- `test_v2_9_63`: its random exchange rates included LBP rates upside down. Such a rate is now turned the right way round, so the test uses rates the right way round and `test_lebanese_bills_2_9_157` checks the turned ones.
- `test_ai_everyday_questions_2_9_150`: the VAT answer is now the quarterly return, rounded up as the return is. The expected amount is calculated by hand in the test.
- `test_expense_pdf_recognition_2_9_150`, `test_pdf_ocr`, `test_purchase_coverage`, `test_supplier_from_pdf_2_9_156`: only the stand-in for the check window takes one more argument (`direct`). What they check is the same.
- `test_v2_9_55`: three programs carry the icon now, not two (Nanza Payroll).
- `test_pdf_ocr`: the two readings of a one-page scan start together on a computer with four cores, so their order is no longer fixed. The order is checked on a small computer, and a new test checks the four-core way. The page image is closed in both (it stayed open).

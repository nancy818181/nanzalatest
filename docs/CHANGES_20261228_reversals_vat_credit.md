# 2.9.162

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

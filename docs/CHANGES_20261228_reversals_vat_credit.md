# 2.9.162

- Cancelling a voucher or an opening (Refresh Opening, Delete Closing & Reopen, Reverse): the reversal was converted at the rate of its own day, so the voucher currency was cancelled but a difference stayed in LBP (or USD). An opening keeps its old rates, so after a refresh the LBP balances could be very wrong. Now a reversal has the same LBP and USD amounts as what it cancels, and the same line currency.
- A difference that is left in USD only (an LBP invoice paid at another rate) goes to the new year with the opening; it was lost.
- Cancelling a salary payment uses the rate of the payment. Cancelling a DOE voucher works; it was refused.
- Refresh Opening corrects the difference an earlier version left in an opening. Books Health Check shows every cancelled voucher that left one ("Cancelled vouchers leave nothing").
- Closing a year again after it was reopened, or after its opening was refreshed, stopped with "FOREIGN KEY constraint failed". It works now.
- Books Health Check: a Q1 VAT return that begins with a credit of the year before was reported as "changed after the VAT return was saved" although nothing had changed.
- AI Accountant: the VAT of a year now begins with the credit of the year before, as in Quarterly VAT.

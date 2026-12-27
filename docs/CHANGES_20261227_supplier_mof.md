# 2.9.156 - supplier and MOF number from the invoice

- The MOF / VAT number of the supplier is read (also from the foot of the page). The number of the open company (Settings, company MOF) is never taken; when two other numbers are left, none is chosen.
- Purchases: the supplier is found by MOF number, then by name. If there is none, Save creates it with its account and MOF number, and says so. An upload that is not saved creates nothing.
- An existing supplier without a number receives the one read. A number already kept is never changed: a difference is shown to be checked.
- Item rows "code, description, quantity unit, price, discount, total" are read, also when their total includes VAT. They are used only when they make the amount before VAT of the invoice.
- The document pane: closing it leaves a strip at the edge that brings it back; a new upload is always shown. The document is not drawn twice during the review.
- Purchases: View PDF beside Upload PDF shows the document of the open purchase, before Save and after it.
- Expenses keep no supplier record, so nothing is created there.

## Expenses: which expense the document is
- The item lines and the name at the top decide. A telephone number, "bank charges on the customer", shipping labels, payment terms and the buyer's name no longer count: before, "Telephone:" at the top of an invoice could make it a telephone expense.
- When the item lines were read and say nothing, a lone word elsewhere on the page is shown as a question, not filled in.
- More words in English, French and Arabic (diesel, A4 paper, toner, law firm, auditing, fire insurance, recharge card, calibration, flyers).
- A "Hotel tax" line is not taken as the VAT of an invoice without VAT. The account opened for an expense shows its name at once.
- Every category was compared with its account of the Lebanese chart. New ones: medical insurance of the staff 6319.4 (it went to 6268), staff meals 6264.3, temporary staff 6265.1,
  subcontractors 6212, leasing and royalties 6250, bank interest 6736, fines 6851.3, donations 6851.1.
- The chart has no account for vehicle fuel: it is proposed under 6261.2 (626120001), to be changed for delivery trucks.
- Goods (pallets, bags, bolts) stay without an expense account: the choice is the user's. Every suggestion is to be checked before Save.

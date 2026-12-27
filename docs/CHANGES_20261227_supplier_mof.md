# 2.9.156 - supplier and MOF number from the invoice

- The MOF / VAT number of the supplier is read (also from the foot of the page). The number of the open company (Settings, company MOF) is never taken; when two other numbers are left, none is chosen.
- Purchases: the supplier is found by MOF number, then by name. If there is none, Save creates it with its account and MOF number, and says so. An upload that is not saved creates nothing.
- An existing supplier without a number receives the one read. A number already kept is never changed: a difference is shown to be checked.
- Item rows "code, description, quantity unit, price, discount, total" are read, also when their total includes VAT. They are used only when they make the amount before VAT of the invoice.
- The document pane: closing it leaves a strip at the edge that brings it back; a new upload is always shown. The document is not drawn twice during the review.
- Expenses keep no supplier record, so nothing is created there.

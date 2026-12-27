# 2.9.155 - documents beside the entry, documents on vouchers, better reading of supplier invoices

## The document beside its entry
- `desktop_document_pane.py`: one pane at the right of the screen (left in Arabic). Page, zoom, Fit, Open, Download, Close; drag its edge to give more room to the entry or to the document, or move it to the other side with the arrows button. Size and side are kept on this computer.
- Purchases, Expenses, Sales Invoice: opening an entry shows its document. A PDF chosen with Upload PDF is shown before Save, to compare it with what was read.
- Close hides the pane until Attachments is pressed. A damaged file is said in the pane; the entry stays usable.

## Journal Voucher and General Journal
- Attach PDF / Attachments on the Journal Voucher. On a new voucher the file is attached when it is saved; if that fails the voucher is saved and the message says so.
- General Journal: Attachments shows the document of the selected line, also the one of the invoice or expense that made it. A paper clip marks the entries that have a document (Uploaded Data too).
- New table `voucher_attachments`; nothing in existing data changes. A document follows its voucher when it is edited and is deleted with it. A closed year accepts no new document.

## Reading supplier invoices (`invoice_amounts.py`, `pdf_import.py`)
- The three amounts must add up; otherwise the printed figures that do are taken. A calculated figure is named, so it is checked before Save.
- Two currency columns: the one in the currency of the invoice. VAT registration numbers and VAT in LBP are not the VAT. Cents are kept.
- "Sold to", "Deliver to", "Client name" and السادة name the buyer, not the supplier; the company is recognised with one letter more or less.
- Numbers in a box ("No : 00281"), "Document #" and before their Arabic label.
- pypdf 7.4.2 (security fixes).

## Limits
- Item lines are still read only from simple tables; they stay to be typed for many scanned invoices.
- Receipts and payments (Payment & Receipt) have no attachments of their own yet.

# Archive (not part of the program)

Moved out of the program folders on 21-12-2026 (audit finding F-15, owner approved). Nothing here is imported, packaged
or run by Nanza Accounting; the files are kept, unchanged, for reference and history.

| Folder | Was | Why it is here |
|---|---|---|
| `nanza_backup/` | `nanza/nanza_backup/` | Timestamped source snapshots taken before earlier edit batches (October 2026). |
| `nanza_delivery_nested_copies/` | `nanza_delivery/nanza/` | Older, diverging copies of core / reports / ui / ai_accountant modules from a review package. The runtime extensions `nanza_delivery/*.py` stay where they are (the program imports them). |
| `django/` | `nanza/django_*.py`, `nanza/templates/`, `nanza/templatetags/` | Django web front-end files; the desktop program does not use Django. The translation catalogues `nanza/locale/` stay (a test checks them against `nanza/translations.json`). |

To restore one: `git mv archive/<folder> <original place>`.

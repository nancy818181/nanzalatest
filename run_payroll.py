"""Start Nanza Payroll: employees, salaries, income tax and NSSF - a separate program with its own data (see nanza/ui/payroll_product.py)."""
import nanza_paths  # noqa: F401
import sys

import payroll_product
import run_desktop

if __name__ == "__main__":
    payroll_product.use()
    sys.exit(run_desktop.run(payroll_product.main))

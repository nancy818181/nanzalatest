# 2.9.165

- Law Update, on the first line of both programs. Green: nothing waits. Red with a number: a law in force is not in the payroll settings, a law is new, or the transport of a finished month is not entered.
- Alert: once a day the program reads the list of laws in the background and tells each new law once for each company. With Yes the administrator puts the figures in the Tax & NSSF settings from their date; saved payrolls do not change. Without internet nothing is shown.
- The list has the laws somebody checked and added to docs/law_updates.json; the program does not read the Official Gazette by itself. Nanza Payroll shows the salary laws only (it listed VAT too).
- Decree 4021 (transport, from 22-10-2026): the new daily amount is used at once in the payroll; it needed the program to be closed. An amount of transport typed by the user is not replaced any more when the days are entered.
- After Save Payroll the figures stay and the line says "saved"; it asked to calculate again.

Sources: Decree 4021 of 14-10-2026, Official Gazette 46 of 22-10-2026 (ALDIC); average price of October 2026, Ministry of Energy, 03-11-2026 (2,757,677 the tin).
Not confirmed: the text read does not say if the average of a month is for the transport of the same month or of the next one; the program uses the same month. The averages of November and December 2026 were not found.
A payroll of October 2026 uses one daily amount for the month: when 1-21 October were paid at 450,000, type the total amount in Transport.

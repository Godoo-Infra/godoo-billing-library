# Known Issues

- **Rounding**: a part month is rounded to the decimals of _Product Unit of Measure_,
  two unless changed. 4 workers for 10 of 30 days is billed as 1.33 rather than 1.3333,
  a few cents under on a typical price.
- **Corrections older than twelve months are not seen.** Each read covers the twelve
  complete months before today and the month under way.
- **A subscription that owes the client is not invoiced.** Odoo skips a recurring
  invoice whose total is zero or negative. A correction that takes the total below zero
  waits for an invoice it fits on; when the service has ended, credit the client by
  hand.
- **A partial credit note is not followed.** Only an invoice cancelled or credited in
  full gives its usage back to the next invoice.
- **A quantity changed by hand on a draft invoice** does not change what the module
  records as billed for that month.
- **A closed subscription that is reopened** can end up billing a service that another
  subscription has taken over since. The usage is still only billed once, by whichever
  invoices first; unlink one of the two lines.
- **The month ends by the server's date**, UTC, as the day Odoo decides a subscription
  is due does.

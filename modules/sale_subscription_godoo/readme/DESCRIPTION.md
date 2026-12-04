# Description

This module bills subscription lines for what GoDoo reports each hosted instance used.

GoDoo bills a channel partner for the services of each instance: its workers, its
storage, a runbot, a replica. The module reads that usage from GoDoo's API with the
company's API key and holds it month by month. A subscription line linked to one of
those services then takes its quantity from the usage:

- Each recurring invoice bills the calendar month before its period, so an invoice
  raised on 10 December bills November.
- A part month is billed by the day: 4 workers for 10 of November's 30 days is a
  quantity of 1.33.
- What GoDoo changes in a month already invoiced goes on the next invoice as the
  difference, up or down.
- The invoice line names the months it bills in place of the coming period Odoo prints
  on a recurring line.

Only the quantity is set. The price, the discount and the description of a line stay as
they were agreed with the client. Lines not linked to a service are invoiced as Odoo
invoices them.

One subscription can bill any number of instances and services: each is a line of its
own. Services GoDoo bills that no subscription line bills are listed, so nothing is
hosted without being billed on.

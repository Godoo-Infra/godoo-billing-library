# Usage

## Link a subscription line to a service

1. Open the subscription and show the **GoDoo Service** and **GoDoo Usage From** columns
   from the column picker of its lines.
2. On the line that bills the service, pick the service. It is named by the instance's
   address and the service, such as `acme.example.com: Workers`, and found by instance,
   customer or GoDoo's product reference.
3. Save. The line's quantity becomes what its next invoice bills.

A service is billed on one line only. Another line asking for it is refused, with the
subscription that already bills it. A cancelled or closed subscription frees its
services.

## What an invoice bills

Each recurring invoice bills a linked line for the calendar month before the period it
invoices, and its description says so:

```text
Hosting Workers
November 2026: 4 for 10 of 30 days, 11/01/2026 to 11/10/2026
November 2026: 6 for 20 of 30 days, 11/11/2026 to 11/30/2026
```

A change of quantity during the month is two runs of days, each billed for its share. A
month GoDoo has corrected since it was invoiced adds a line such as
`October 2026 corrected: +2.00`.

Between invoices the subscription line shows the quantity of the last month read, with
anything still to bill from earlier months. That figure changes every month, and each
change is logged on the subscription.

## Where a line starts

**GoDoo Usage From** is the first month the line bills. When a service is linked it is
set to the month the subscription's next invoice bills, so months invoiced before the
link are never billed again. Set it earlier to bill months that were never invoiced.

## Services still to link

_Subscriptions > Subscriptions > GoDoo Services_ opens on the services no running
subscription bills. Turn **Rebilled** off for a service no client pays for, such as one
of your own instances, and it leaves that list.

A service with no line is never added to a subscription automatically: the price is
yours to set.

## Deleted, cancelled and credited invoices

Usage billed on an invoice that is deleted, cancelled or credited in full is billed
again on the subscription's next invoice.

## Renewals and upsells

A renewal carries the links of the subscription it replaces and bills the services from
the day it is confirmed. An upsell carries no links: the quantity of a linked line comes
from usage, not from an upsell.

## When GoDoo cannot be reached

Invoicing goes on. Linked lines bill nothing new on that invoice, and the months missed
are billed on the next one after usage has been read. The failure is in the server log,
and _Settings > Sales > GoDoo_ shows the day usage was last read.

# Configuration

## API access

Go to _Settings > Sales > GoDoo_ and enter:

- **API URL**: GoDoo's API, already filled in.
- **API key**: the key GoDoo issued to your organisation. Any of the organisation's
  keys reads usage; the key needs no billing access, as usage carries no prices.

Click _Read Usage Now_ to check the key and load the last twelve months. From then on
usage is read once a day by the scheduled action that creates recurring invoices, just
before it invoices.

Each company holds its own URL, key and usage.

## Products

A line can only be linked to a service when its product is recurring and its invoicing
policy is _Ordered quantities_. Any such product can be used, and the same product can
bill different services on different lines: the link is on the line, not the product.

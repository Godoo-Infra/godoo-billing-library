import calendar
from datetime import date

from freezegun import freeze_time

from odoo import fields
from odoo.fields import Command

from odoo.addons.sale_subscription.tests.common_sale_subscription import (
    TestSubscriptionCommon,
)

# Products as GoDoo's API names them. The runbot has no reference of its own,
# which GoDoo does not require of the services its staff add by hand.
WORKERS = {"id": 11, "code": "GODOO-WORKER-OPT", "name": "Workers (Optimised CPU)"}
STORAGE = {"id": 12, "code": "GODOO-STORAGE", "name": "Storage (GB)"}
RUNBOT = {"id": 13, "code": None, "name": "Runbot"}

# Nothing listens on the discard port, so a request to it is refused at once.
UNREACHABLE = "http://127.0.0.1:9/api/v1"


def row(
    month="2026-11",
    quantity=4,
    slug="acme",
    product=WORKERS,
    run=1,
    first=1,
    last=None,
    customer="Acme Pty Ltd",
):
    """One row of GET /billing/usage, as GoDoo's API returns it: what a run of
    days of one service used in one month, from day ``first`` to day ``last``
    of it (the whole month unless given)."""
    year, number = (int(part) for part in month.split("-"))
    month_days = calendar.monthrange(year, number)[1]
    last = last or month_days
    return {
        "service_id": run,
        "month": month,
        "instance": {
            "slug": slug,
            "uuid": None,
            "fqdn": f"{slug}.godoo.example",
            "customer": customer and {"id": 7, "name": customer},
        },
        "product": dict(product),
        "quantity": quantity,
        "date_from": f"{month}-{first:02d}",
        "date_to": f"{month}-{last:02d}",
        "days": last - first + 1,
        "month_days": month_days,
    }


class GodooUsageCase(TestSubscriptionCommon):
    """Subscriptions invoiced on the 9th of the month, as the first channel
    partner to use the module invoices its own, and usage read from rows
    shaped as GoDoo's API returns them."""

    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.Service = cls.env["godoo.service"]
        products = cls.env["product.product"].create(
            [
                {
                    "name": name,
                    "type": "service",
                    "recurring_invoice": True,
                    "list_price": price,
                    "taxes_id": [Command.clear()],
                }
                for name, price in (
                    ("Hosting Workers", 90.0),
                    ("Hosting Storage", 0.25),
                    ("Support Plan", 300.0),
                )
            ]
        )
        cls.workers, cls.storage, cls.support = products

    @classmethod
    def read(cls, day, *rows, company=None):
        """Take in ``rows`` as the usage GoDoo reported on ``day``."""
        cls.Service._import_usage(
            company or cls.company, list(rows), date.fromisoformat(day)
        )

    @classmethod
    def service(cls, slug="acme", product=WORKERS, company=None):
        return cls.Service.search(
            [
                ("company_id", "=", (company or cls.company).id),
                ("instance_slug", "=", slug),
                ("product_ref", "=", product["id"]),
            ]
        )

    @classmethod
    def subscribe(cls, *lines, next_invoice="2026-12-09", partner=None):
        """A monthly subscription confirmed on 9 November 2026 with one line
        per (product, quantity) given, whose next invoice is for the period
        starting on ``next_invoice``: earlier periods count as invoiced."""
        with freeze_time("2026-11-09"):
            order = cls.env["sale.order"].create(
                {
                    "partner_id": (partner or cls.partner).id,
                    "is_subscription": True,
                    "recurrence_id": cls.recurrence_month.id,
                    "order_line": [
                        Command.create(
                            {
                                "product_id": product.id,
                                "product_uom_qty": quantity,
                                "price_unit": product.list_price,
                            }
                        )
                        for product, quantity in lines
                    ],
                }
            )
            order.action_confirm()
        order.next_invoice_date = fields.Date.to_date(next_invoice)
        return order

    @classmethod
    def link(cls, order, product, service):
        """Bill ``service`` on the order's line for ``product``, and return
        the line."""
        line = order.order_line.filtered(lambda line: line.product_id == product)
        line.godoo_service_id = service
        return line

    @classmethod
    def invoice(cls, order, day, automatic=True):
        """The order's recurring invoice created on ``day``: posted when
        ``automatic``, as the scheduled action leaves it, else a draft."""
        with freeze_time(day):
            return order._create_recurring_invoice(automatic=automatic)

    def invoice_line(self, invoice, product):
        line = invoice.invoice_line_ids.filtered(
            lambda line: line.product_id == product
        )
        self.assertEqual(
            len(line),
            1,
            f"{invoice.display_name} should bill {product.name} on one line, "
            f"its lines are {invoice.invoice_line_ids.mapped('name')}",
        )
        return line

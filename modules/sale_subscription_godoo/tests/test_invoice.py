from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import STORAGE, GodooUsageCase, row


@tagged("post_install", "-at_install")
class TestInvoice(GodooUsageCase):
    """A subscription invoiced on the 9th for the month from that day. Its
    invoice of 10 December bills the usage of November."""

    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.order = cls.subscribe((cls.workers, 3), (cls.support, 1))
        cls.line = cls.order.order_line[0]

    def bill_november(self, *rows):
        """Read ``rows`` on 1 December, link the workers, and return the
        workers line of the invoice of 10 December."""
        self.read("2026-12-01", *rows)
        self.link(self.order, self.workers, self.service())
        invoice = self.invoice(self.order, "2026-12-10")
        return self.invoice_line(invoice, self.workers)

    def test_the_invoice_bills_the_month_before_its_period(self):
        """December's invoice bills November's usage and says so, in place
        of the coming period Odoo prints on a recurring line."""
        invoiced = self.bill_november(row(quantity=4))
        self.assertEqual(invoiced.move_id.state, "posted")
        self.assertEqual(invoiced.quantity, 4.0)
        self.assertEqual(invoiced.price_subtotal, 360.0)
        self.assertEqual(invoiced.name, "Hosting Workers\nNovember 2026: 4")
        usage = self.service().usage_ids
        self.assertRecordValues(
            invoiced.godoo_usage_invoiced_ids, [{"usage_id": usage.id, "quantity": 4.0}]
        )
        self.assertEqual(usage.quantity_invoiced, 4.0)
        # Odoo's own period is kept on the line: the subscription moves on by it.
        self.assertEqual(invoiced.subscription_start_date, date(2026, 12, 9))
        self.assertEqual(self.order.next_invoice_date, date(2027, 1, 9))

    def test_a_salesperson_links_and_invoices_their_subscription(self):
        """Linking a service and invoicing by hand need no more than the
        rights of a salesperson, who sees usage but cannot change it."""
        salesman = self.company_data["default_user_salesman"]
        self.read("2026-12-01", row(quantity=4))
        self.order.user_id = salesman
        order = self.order.with_user(salesman)
        service = self.service().with_user(salesman)
        self.assertEqual(service.usage_ids.quantity_due, 4.0)
        with self.assertRaises(AccessError):
            service.usage_ids.quantity = 40
        with self.assertRaises(AccessError):
            service.rebilled = False
        self.link(order, self.workers, service)
        draft = self.invoice(order, "2026-12-10", automatic=False)
        invoiced = self.invoice_line(draft, self.workers)
        self.assertEqual(invoiced.quantity, 4.0)
        self.assertEqual(self.service().usage_ids.quantity_invoiced, 4.0)

    def test_a_line_not_linked_is_invoiced_as_odoo_does(self):
        self.bill_november(row(quantity=4))
        support = self.invoice_line(self.order.invoice_ids, self.support)
        self.assertEqual(support.quantity, 1.0)
        self.assertIn("1 Month", support.name)
        self.assertIn("12/09/2026", support.name)
        self.assertFalse(support.godoo_usage_invoiced_ids)

    def test_a_part_month_is_billed_by_the_day(self):
        """Two runs in the month are each billed for their days, and named
        with them."""
        invoiced = self.bill_november(
            row(quantity=4, first=1, last=10, run=1),
            row(quantity=6, first=11, last=30, run=2),
        )
        self.assertEqual(invoiced.quantity, 5.33, "1.33 and 4.00")
        self.assertEqual(
            invoiced.name,
            "Hosting Workers\n"
            "November 2026: 4 for 10 of 30 days, 11/01/2026 to 11/10/2026\n"
            "November 2026: 6 for 20 of 30 days, 11/11/2026 to 11/30/2026",
        )
        self.assertEqual(
            invoiced.godoo_usage_invoiced_ids.mapped("quantity"), [1.33, 4.0]
        )

    def test_the_next_invoice_bills_the_next_month_only(self):
        self.bill_november(row(quantity=4))
        self.read("2027-01-01", row(quantity=4), row(month="2026-12", quantity=5))
        self.assertEqual(self.line.product_uom_qty, 5.0)
        invoice = self.invoice(self.order, "2027-01-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 5.0)
        self.assertEqual(invoiced.name, "Hosting Workers\nDecember 2026: 5")

    def test_usage_not_read_since_is_not_billed_again(self):
        """Without a read in January, January's invoice has no new month to
        bill: November is not billed twice."""
        self.bill_november(row(quantity=4))
        invoice = self.invoice(self.order, "2027-01-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 0.0)
        self.assertEqual(invoiced.name, "Hosting Workers")
        self.assertFalse(invoiced.godoo_usage_invoiced_ids)
        # December is billed with January once it has been read.
        self.read(
            "2027-02-01",
            row(quantity=4),
            row(month="2026-12", quantity=5),
            row(month="2027-01", quantity=6),
        )
        self.assertEqual(self.line.product_uom_qty, 11.0)
        invoice = self.invoice(self.order, "2027-02-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 11.0)
        self.assertEqual(
            invoiced.name, "Hosting Workers\nDecember 2026: 5\nJanuary 2027: 6"
        )

    def test_a_correction_is_billed_as_the_difference(self):
        """What GoDoo changes in a month already invoiced goes on the next
        invoice as the difference, up or down."""
        self.bill_november(row(quantity=4), row(product=STORAGE, quantity=100, run=2))
        self.read(
            "2027-01-01",
            row(quantity=6),
            row(month="2026-12", quantity=6),
            row(product=STORAGE, quantity=100, run=2),
        )
        self.assertEqual(self.line.product_uom_qty, 8.0, "December's 6 and 2 more")
        invoice = self.invoice(self.order, "2027-01-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 8.0)
        self.assertEqual(
            invoiced.name,
            "Hosting Workers\nNovember 2026 corrected: +2.00\nDecember 2026: 6",
        )
        november = self.service().usage_ids.filtered(lambda u: u.month.month == 11)
        self.assertEqual(november.quantity_invoiced, 6.0)
        # November then turns out to have ended on the 15th: 3 of its 6 go back.
        self.read(
            "2027-02-01",
            row(quantity=6, last=15),
            row(month="2026-12", quantity=6),
            row(month="2027-01", quantity=6),
        )
        invoice = self.invoice(self.order, "2027-02-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 3.0)
        self.assertEqual(
            invoiced.name,
            "Hosting Workers\nNovember 2026 corrected: -3.00\nJanuary 2027: 6",
        )
        self.assertEqual(november.quantity_invoiced, 3.0)

    def test_a_run_gone_from_godoo_is_credited(self):
        """A run GoDoo no longer reports was billed for nothing: the next
        invoice takes it back."""
        self.bill_november(row(quantity=4, run=1))
        self.read("2027-01-01", row(month="2026-12", quantity=5, run=2))
        invoice = self.invoice(self.order, "2027-01-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 1.0)
        self.assertEqual(
            invoiced.name,
            "Hosting Workers\nNovember 2026 corrected: -4.00\nDecember 2026: 5",
        )

    def test_a_deleted_draft_invoice_leaves_its_usage_to_the_next(self):
        self.read("2026-12-01", row(quantity=4))
        self.link(self.order, self.workers, self.service())
        usage = self.service().usage_ids
        draft = self.invoice(self.order, "2026-12-10", automatic=False)
        self.assertEqual(draft.state, "draft")
        self.assertEqual(usage.quantity_invoiced, 4.0, "a draft bills it already")
        draft.unlink()
        self.assertEqual(usage.quantity_invoiced, 0.0)
        invoice = self.invoice(self.order, "2026-12-11")
        self.assertEqual(self.invoice_line(invoice, self.workers).quantity, 4.0)

    def test_a_cancelled_invoice_bills_nothing(self):
        self.read("2026-12-01", row(quantity=4))
        self.link(self.order, self.workers, self.service())
        draft = self.invoice(self.order, "2026-12-10", automatic=False)
        draft.button_cancel()
        self.assertEqual(self.service().usage_ids.quantity_invoiced, 0.0)
        invoice = self.invoice(self.order, "2026-12-11")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 4.0)
        self.assertEqual(invoiced.name, "Hosting Workers\nNovember 2026: 4")

    def test_an_invoice_credited_in_full_bills_nothing(self):
        """Crediting an invoice in full gives its usage back, to be billed on
        the subscription's next invoice."""
        invoiced = self.bill_november(row(quantity=4))
        usage = self.service().usage_ids
        invoiced.move_id._reverse_moves(
            [{"date": date(2026, 12, 15), "ref": "Raised in error"}], cancel=True
        )
        self.assertEqual(invoiced.move_id.payment_state, "reversed")
        self.assertEqual(usage.quantity_invoiced, 0.0)
        self.read("2027-01-01", row(quantity=4), row(month="2026-12", quantity=5))
        self.assertEqual(self.line.product_uom_qty, 9.0)
        invoice = self.invoice(self.order, "2027-01-10")
        again = self.invoice_line(invoice, self.workers)
        self.assertEqual(again.quantity, 9.0)
        self.assertEqual(
            again.name, "Hosting Workers\nNovember 2026: 4\nDecember 2026: 5"
        )

    def test_months_before_the_start_are_never_billed(self):
        """Usage from before a line starts billing it was billed some other
        way, and neither it nor a later correction of it is invoiced."""
        self.read(
            "2026-12-01",
            row(month="2026-10", quantity=9),
            row(month="2026-11", quantity=4),
        )
        self.link(self.order, self.workers, self.service())
        invoice = self.invoice(self.order, "2026-12-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 4.0)
        self.assertEqual(invoiced.name, "Hosting Workers\nNovember 2026: 4")
        self.read(
            "2027-01-01",
            row(month="2026-10", quantity=1),
            row(month="2026-11", quantity=4),
            row(month="2026-12", quantity=4),
        )
        invoice = self.invoice(self.order, "2027-01-10")
        self.assertEqual(self.invoice_line(invoice, self.workers).quantity, 4.0)

    def test_a_late_subscription_catches_up_a_month_at_a_time(self):
        """Each invoice of a subscription behind on its invoicing bills the
        month before its own period."""
        order = self.subscribe(
            (self.workers, 1),
            (self.support, 1),
            next_invoice="2026-10-09",
            partner=self.user_portal.partner_id,
        )
        rows = (
            row(month="2026-09", quantity=1),
            row(month="2026-10", quantity=2),
            row(month="2026-11", quantity=3),
        )
        self.read("2026-12-01", *rows)
        line = self.link(order, self.workers, self.service())
        self.assertEqual(line.godoo_usage_start, date(2026, 9, 1))
        for expected, name in (
            (1.0, "September 2026: 1"),
            (2.0, "October 2026: 2"),
            (3.0, "November 2026: 3"),
        ):
            self.assertEqual(line.product_uom_qty, expected, "shown before invoicing")
            invoice = self.invoice(order, "2026-12-10")
            invoiced = self.invoice_line(invoice, self.workers)
            self.assertEqual(invoiced.quantity, expected)
            self.assertEqual(invoiced.name, f"Hosting Workers\n{name}")
            # The next read shows what the next catch-up invoice bills.
            self.read("2026-12-10", *rows)
        self.assertEqual(order.next_invoice_date, date(2027, 1, 9))

    def test_the_last_part_month_of_a_service_is_billed(self):
        """A service ended in November is billed its days of November in
        December, though nothing runs any more; and nothing after that."""
        order = self.subscribe((self.workers, 3), partner=self.user_portal.partner_id)
        self.read("2026-12-01", row(quantity=4, last=10))
        line = self.link(order, self.workers, self.service())
        self.assertEqual(line.product_uom_qty, 1.33)
        invoice = self.invoice(order, "2026-12-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 1.33)
        self.assertEqual(invoiced.price_subtotal, 119.7)
        self.read("2027-01-01", row(quantity=4, last=10))
        self.assertEqual(line.product_uom_qty, 0.0)
        self.assertFalse(
            self.invoice(order, "2027-01-10"),
            "a subscription with nothing to bill is not invoiced",
        )

    def test_the_invoice_is_worded_in_the_clients_language(self):
        self.env["res.lang"]._activate_lang("fr_FR")
        self.partner.lang = "fr_FR"
        invoiced = self.bill_november(row(quantity=4, last=10))
        self.assertIn("novembre 2026", invoiced.name)
        self.assertIn("01/11/2026", invoiced.name, "dates as the client reads them")

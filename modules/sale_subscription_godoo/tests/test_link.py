from datetime import date

from freezegun import freeze_time

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from .common import STORAGE, GodooUsageCase, row


@tagged("post_install", "-at_install")
class TestLink(GodooUsageCase):
    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.read(
            "2026-12-01",
            row(quantity=4),
            row(product=STORAGE, quantity=100, run=2),
        )
        cls.order = cls.subscribe((cls.workers, 3), (cls.support, 1))

    def test_linking_starts_with_the_month_the_next_invoice_bills(self):
        """A line linked before its subscription's December invoice bills
        from November, and shows November's usage at once."""
        line = self.link(self.order, self.workers, self.service())
        self.assertEqual(line.godoo_usage_start, date(2026, 11, 1))
        self.assertEqual(line.product_uom_qty, 4.0, "what GoDoo reports, not the 3")
        self.assertEqual(self.order.order_line[1].product_uom_qty, 1.0)

    def test_linking_after_the_invoice_waits_for_the_next_month(self):
        """Linked once December's invoice is out, the line starts with
        December and keeps its quantity until December can be billed."""
        self.order.next_invoice_date = date(2027, 1, 9)
        line = self.link(self.order, self.workers, self.service())
        self.assertEqual(line.godoo_usage_start, date(2026, 12, 1))
        self.assertEqual(line.product_uom_qty, 3.0, "November was billed by hand")
        self.read("2027-01-01", row(), row(month="2026-12", quantity=6))
        self.assertEqual(line.product_uom_qty, 6.0)

    def test_unlinking_clears_the_start(self):
        line = self.link(self.order, self.workers, self.service())
        line.godoo_service_id = False
        self.assertFalse(line.godoo_usage_start)
        self.assertEqual(line.product_uom_qty, 4.0, "left as it was")

    def test_a_chosen_start_is_kept_and_applies_at_once(self):
        """The start can be moved by hand: the line then shows what it will
        bill from there."""
        self.read(
            "2026-12-01",
            row(month="2026-10", quantity=2, run=1),
            row(month="2026-11", quantity=4, run=1),
        )
        line = self.link(self.order, self.workers, self.service())
        self.assertEqual(line.product_uom_qty, 4.0)
        line.godoo_usage_start = date(2026, 10, 1)
        self.assertEqual(line.product_uom_qty, 6.0, "October's 2 with November's 4")

    def test_the_price_and_discount_of_a_line_are_kept(self):
        """Usage sets the quantity of a line and nothing else: a price and a
        discount agreed with the client stay, whatever the pricelist says."""
        line = self.order.order_line[0]
        line.write({"price_unit": 75.0, "discount": 30.0})
        self.link(self.order, self.workers, self.service())
        self.assertRecordValues(
            line, [{"product_uom_qty": 4.0, "price_unit": 75.0, "discount": 30.0}]
        )
        self.read("2026-12-02", row(quantity=7))
        self.assertRecordValues(
            line,
            [
                {
                    "product_uom_qty": 7.0,
                    "price_unit": 75.0,
                    "discount": 30.0,
                    "price_subtotal": 367.5,
                }
            ],
        )

    def test_a_change_of_quantity_is_logged_on_the_subscription(self):
        """Odoo notes each change of an ordered quantity on a confirmed
        order: usage changing it month by month leaves that trail."""
        self.link(self.order, self.workers, self.service())
        self.read("2026-12-02", row(quantity=7))
        notes = self.order.message_ids.filtered(
            lambda message: "ordered quantity has been updated" in message.body
        )
        self.assertEqual(len(notes), 2, "one for the link, one for the read")
        self.assertIn("7.0", notes[0].body)
        self.assertFalse(notes.mapped("notified_partner_ids"), "nobody is emailed")

    def test_a_quotation_line_can_be_linked(self):
        """A quotation has no invoice date yet: it is taken to start today."""
        with freeze_time("2026-12-04"):
            quotation = self.env["sale.order"].create(
                {
                    "partner_id": self.partner.id,
                    "is_subscription": True,
                    "recurrence_id": self.recurrence_month.id,
                    "order_line": [
                        Command.create(
                            {
                                "product_id": self.storage.id,
                                "godoo_service_id": self.service(product=STORAGE).id,
                            }
                        )
                    ],
                }
            )
            line = quotation.order_line
            self.assertEqual(line.godoo_usage_start, date(2026, 11, 1))
            self.assertEqual(line.product_uom_qty, 100.0)

    def test_a_service_is_billed_on_one_line_only(self):
        line = self.link(self.order, self.workers, self.service())
        second = self.env["sale.order.line"].create(
            {"order_id": self.order.id, "product_id": self.workers.id}
        )
        with self.assertRaisesRegex(ValidationError, "already billed on"):
            second.godoo_service_id = line.godoo_service_id
        other = self.subscribe((self.workers, 1), partner=self.user_portal.partner_id)
        with self.assertRaisesRegex(ValidationError, self.order.name):
            self.link(other, self.workers, self.service())

    def test_a_closed_subscription_frees_its_services(self):
        """Once a subscription is closed its services can be billed on
        another, and count as still to link until they are."""
        service = self.service()
        self.link(self.order, self.workers, service)
        self.assertEqual(service.sale_line_id.order_id, self.order)
        self.assertEqual(service.order_partner_id, self.partner)
        to_link = [("rebilled", "=", True), ("sale_line_id", "=", False)]
        self.assertNotIn(service, self.Service.search(to_link))
        self.assertIn(self.service(product=STORAGE), self.Service.search(to_link))
        self.order.set_close()
        self.assertFalse(service.sale_line_id)
        self.assertIn(service, self.Service.search(to_link))
        other = self.subscribe((self.workers, 1), partner=self.user_portal.partner_id)
        line = self.link(other, self.workers, service)
        self.assertEqual(service.sale_line_id, line)

    def test_a_service_not_rebilled_is_not_to_link(self):
        service = self.service()
        service.rebilled = False
        self.assertNotIn(
            service,
            self.Service.search(
                [("rebilled", "=", True), ("sale_line_id", "=", False)]
            ),
        )

    def test_only_a_recurring_product_on_ordered_quantities(self):
        """Usage sets the ordered quantity each month, which only an invoice
        of ordered quantities on a recurring line bills."""
        line = self.order.order_line[0]
        self.workers.invoice_policy = "delivery"
        with self.assertRaisesRegex(ValidationError, "ordered quantities"):
            line.godoo_service_id = self.service()
        self.workers.invoice_policy = "order"
        self.workers.recurring_invoice = False
        with self.assertRaisesRegex(ValidationError, "recurring product"):
            line.godoo_service_id = self.service()

    def test_a_copied_order_is_not_linked(self):
        self.link(self.order, self.workers, self.service())
        copy = self.order.copy()
        self.assertFalse(copy.order_line.godoo_service_id)
        self.assertFalse(any(copy.order_line.mapped("godoo_usage_start")))

    def test_a_renewal_takes_over_the_links(self):
        """Renewing a subscription carries each link and its start to the
        renewal, which bills the services from the day it is confirmed: Odoo
        locks the subscription renewed, and closes it when its period ends."""
        service = self.service()
        line = self.link(self.order, self.workers, service)
        line.godoo_usage_start = date(2026, 10, 1)
        with freeze_time("2026-12-04"):
            renewal = self.env["sale.order"].browse(
                self.order.prepare_renewal_order()["res_id"]
            )
            renewed = renewal.order_line.filtered("godoo_service_id")
            self.assertEqual(renewed.product_id, self.workers)
            self.assertEqual(renewed.godoo_service_id, service)
            self.assertEqual(renewed.godoo_usage_start, date(2026, 10, 1))
            self.assertEqual(service.sale_line_id, line, "still the one invoiced")
            renewal.action_confirm()
        self.assertEqual(self.order.state, "done")
        self.assertEqual(service.sale_line_id, renewed)
        self.assertEqual(renewal.next_invoice_date, date(2026, 12, 9))
        invoice = self.invoice(renewal, "2026-12-10")
        invoiced = self.invoice_line(invoice, self.workers)
        self.assertEqual(invoiced.quantity, 4.0)
        self.assertEqual(invoiced.name, "Hosting Workers\nNovember 2026: 4")

    def test_an_upsell_is_not_linked(self):
        """An upsell adds to its subscription's quantities, which usage sets
        on a linked line: it carries no link of its own."""
        self.link(self.order, self.workers, self.service())
        with freeze_time("2026-12-04"):
            upsell = self.env["sale.order"].browse(
                self.order.prepare_upsell_order()["res_id"]
            )
        self.assertTrue(upsell.order_line.filtered("product_id"))
        self.assertFalse(upsell.order_line.godoo_service_id)

    def test_a_locked_or_closed_order_keeps_its_quantity(self):
        """A read leaves alone the lines Odoo would refuse to change, and
        those no longer invoiced."""
        line = self.link(self.order, self.workers, self.service())
        self.order.state = "done"
        self.read("2026-12-02", row(quantity=9))
        self.assertEqual(line.product_uom_qty, 4.0, "locked")
        self.order.state = "sale"
        self.order.set_close()
        self.read("2026-12-03", row(quantity=9))
        self.assertEqual(line.product_uom_qty, 4.0, "closed")

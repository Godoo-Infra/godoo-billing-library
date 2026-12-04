from datetime import date

from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import UNREACHABLE, GodooUsageCase, row

LOGGER = "odoo.addons.sale_subscription_godoo.models.godoo_service"


@tagged("post_install", "-at_install")
class TestSync(GodooUsageCase):
    """Reading from GoDoo's API when it cannot be read. What a read that
    succeeds takes in is covered from the rows up, in the other tests."""

    @classmethod
    def unreachable(cls, company=None):
        (company or cls.company).write(
            {"godoo_api_url": UNREACHABLE, "godoo_api_key": "not-a-real-key"}
        )

    def test_a_company_without_a_key_is_asked_for_one(self):
        self.assertEqual(
            self.company.godoo_api_url,
            "https://controller.godoo.me/api/v1",
            "a company starts with GoDoo's own address",
        )
        with self.assertRaisesRegex(UserError, "API URL and key of"):
            self.Service._sync(self.company)

    def test_an_api_that_cannot_be_reached_is_reported(self):
        """The error names what failed, and nothing counts as read."""
        self.unreachable()
        with self.assertRaisesRegex(UserError, "usage could not be read") as error:
            self.Service._sync(self.company)
        self.assertIn("127.0.0.1", str(error.exception))
        self.assertNotIn("not-a-real-key", str(error.exception))
        self.assertFalse(self.company.godoo_usage_date)

    def test_the_settings_save_the_key_and_read(self):
        """Read Usage Now saves what was entered, and reports a failure to
        the user who pressed it."""
        settings = self.env["res.config.settings"].create(
            {"godoo_api_url": UNREACHABLE, "godoo_api_key": "not-a-real-key"}
        )
        self.assertEqual(self.company.godoo_api_url, UNREACHABLE)
        self.assertEqual(self.company.godoo_api_key, "not-a-real-key")
        with self.assertRaisesRegex(UserError, "usage could not be read"):
            settings.action_godoo_sync()

    def test_the_key_is_for_administrators_only(self):
        salesman = self.company_data["default_user_salesman"]
        self.company.godoo_api_key = "not-a-real-key"
        fields = self.env["res.company"].with_user(salesman).fields_get()
        self.assertNotIn("godoo_api_key", fields)
        self.assertIn("godoo_usage_date", fields)

    @freeze_time("2026-12-10")
    def test_only_companies_with_a_key_not_read_today_are_read(self):
        """The scheduled read logs the company it could not read, and tries
        neither a company with no key nor one already read today."""
        other = self.company_data_2["company"]
        with self.assertNoLogs(LOGGER, level="ERROR"):
            self.Service._sync_all()
        self.unreachable()
        self.unreachable(other)
        other.godoo_usage_date = date(2026, 12, 10)
        with self.assertLogs(LOGGER, level="ERROR") as logs:
            self.Service._sync_all()
        self.assertEqual(len(logs.records), 1, logs.output)
        self.assertIn(self.company.name, logs.output[0])
        other.godoo_usage_date = date(2026, 12, 9)
        with self.assertLogs(LOGGER, level="ERROR") as logs:
            self.Service._sync_all()
        self.assertEqual(len(logs.records), 2, logs.output)

    def test_invoicing_goes_on_when_usage_cannot_be_read(self):
        """The scheduled action reads usage before it invoices. When GoDoo
        cannot be reached it still invoices, billing what was read last."""
        self.read("2026-12-01", row(quantity=4))
        order = self.subscribe((self.workers, 3), (self.support, 1))
        self.link(order, self.workers, self.service())
        self.unreachable()
        with freeze_time("2026-12-10"), self.assertLogs(LOGGER, level="ERROR") as logs:
            self.env["sale.order"]._cron_recurring_create_invoice()
        self.assertIn("was not read", logs.output[0])
        self.assertEqual(self.company.godoo_usage_date, date(2026, 12, 1))
        invoice = order.invoice_ids
        self.assertEqual(invoice.state, "posted")
        self.assertEqual(self.invoice_line(invoice, self.workers).quantity, 4.0)
        self.assertEqual(self.invoice_line(invoice, self.support).quantity, 1.0)

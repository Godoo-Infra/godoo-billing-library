from datetime import date

from odoo.tests import tagged

from .common import RUNBOT, STORAGE, WORKERS, GodooUsageCase, row


@tagged("post_install", "-at_install")
class TestUsageRead(GodooUsageCase):
    def test_months_read(self):
        """Each read covers the twelve complete months before today, and the
        month under way."""
        self.assertEqual(
            self.Service._usage_months(date(2026, 12, 4)),
            (date(2025, 12, 1), date(2026, 12, 1)),
        )
        self.assertEqual(
            self.Service._usage_months(date(2027, 1, 31)),
            (date(2026, 1, 1), date(2027, 1, 1)),
        )

    def test_usage_month_follows_the_read(self):
        """Usage is billed up to the last month complete when it was read."""
        self.assertFalse(self.company._godoo_usage_month(), "nothing read yet")
        self.read("2026-12-01")
        self.assertEqual(self.company.godoo_usage_date, date(2026, 12, 1))
        self.assertEqual(self.company._godoo_usage_month(), date(2026, 11, 1))
        self.read("2026-12-31")
        self.assertEqual(self.company._godoo_usage_month(), date(2026, 11, 1))
        self.read("2027-01-01")
        self.assertEqual(self.company._godoo_usage_month(), date(2026, 12, 1))

    def test_services_and_usage_are_added(self):
        """A read adds one service per instance and product, and one usage
        per run and month."""
        self.read(
            "2026-12-01",
            row(quantity=4),
            row(product=STORAGE, quantity=100, run=2),
            row(product=RUNBOT, quantity=1, run=3),
            row(slug="beta", quantity=2, run=4, customer=None),
        )
        services = self.Service.search([("company_id", "=", self.company.id)])
        self.assertEqual(
            sorted(services.mapped(lambda s: (s.instance_slug, s.product_ref))),
            [("acme", 11), ("acme", 12), ("acme", 13), ("beta", 11)],
        )
        workers = self.service()
        self.assertRecordValues(
            workers,
            [
                {
                    "instance": "acme.godoo.example",
                    "customer": "Acme Pty Ltd",
                    "code": "GODOO-WORKER-OPT",
                    "name": "Workers (Optimised CPU)",
                    "rebilled": True,
                    "quantity": 4.0,
                }
            ],
        )
        self.assertEqual(
            workers.display_name, "acme.godoo.example: Workers (Optimised CPU)"
        )
        self.assertRecordValues(
            workers.usage_ids,
            [
                {
                    "run": 1,
                    "month": date(2026, 11, 1),
                    "quantity": 4,
                    "date_from": date(2026, 11, 1),
                    "date_to": date(2026, 11, 30),
                    "quantity_due": 4.0,
                    "quantity_invoiced": 0.0,
                }
            ],
        )
        self.assertFalse(self.service(product=RUNBOT).code, "GoDoo gave no reference")
        self.assertFalse(self.service("beta").customer, "GoDoo named no customer")

    def test_part_month_is_prorated_by_the_day(self):
        """A run covering part of its month is due that share of its
        quantity, rounded as quantities are."""
        self.read(
            "2027-03-01",
            row(month="2026-11", quantity=4, first=1, last=10, run=1),
            row(month="2026-11", quantity=6, first=11, last=30, run=2),
            row(month="2027-02", quantity=3, first=15, last=28, run=2),
        )
        due = {
            (usage.month, usage.run): usage.quantity_due
            for usage in self.service().usage_ids
        }
        self.assertEqual(
            due,
            {
                (date(2026, 11, 1), 1): 1.33,  # 4 x 10 / 30
                (date(2026, 11, 1), 2): 4.0,  # 6 x 20 / 30
                (date(2027, 2, 1), 2): 1.5,  # 3 x 14 / 28
            },
        )

    def test_last_month_sums_the_runs_of_the_month_read(self):
        """A service's last month is what all its runs used in the last
        complete month, not the month under way."""
        self.read(
            "2026-12-01",
            row(month="2026-11", quantity=2, first=1, last=15, run=1),
            row(month="2026-11", quantity=4, first=16, last=30, run=2),
            row(month="2026-12", quantity=8, run=2),
        )
        self.assertEqual(self.service().quantity, 3.0)

    def test_reading_again_updates_in_place(self):
        """What GoDoo changed since the last read is brought up to date, with
        no second copy of anything."""
        self.read("2026-12-01", row(quantity=4))
        service = self.service()
        usage = service.usage_ids
        changed = row(quantity=6, first=1, last=20)
        changed["instance"]["fqdn"] = "acme.example.com"
        changed["instance"]["customer"]["name"] = "Acme Holdings"
        changed["product"]["name"] = "Workers"
        self.read("2026-12-02", changed)
        self.assertEqual(self.service(), service, "the same service")
        self.assertRecordValues(
            service,
            [
                {
                    "instance": "acme.example.com",
                    "customer": "Acme Holdings",
                    "name": "Workers",
                }
            ],
        )
        self.assertEqual(service.usage_ids, usage, "the same usage")
        self.assertRecordValues(
            usage, [{"quantity": 6, "date_to": date(2026, 11, 20), "quantity_due": 4.0}]
        )

    def test_usage_no_longer_reported_is_zeroed(self):
        """A run GoDoo no longer reports for a month read is zeroed, so what
        was invoiced for it is credited. Months outside the read are kept."""
        self.read("2026-01-01", row(month="2025-12", quantity=9, run=1))
        self.read(
            "2026-12-01",
            row(month="2026-10", quantity=5, run=2),
            row(month="2026-11", quantity=4, run=3),
        )
        # Twelve months on, December 2025 is still read; a month later it is
        # not, and neither read reports run 2's October any more.
        self.read("2026-12-02", row(month="2026-11", quantity=4, run=3))
        quantities = {usage.month: usage.quantity for usage in self.service().usage_ids}
        self.assertEqual(
            quantities,
            {date(2025, 12, 1): 0, date(2026, 10, 1): 0, date(2026, 11, 1): 4},
        )
        self.read("2027-01-01", row(month="2026-11", quantity=4, run=3))
        self.read("2027-01-02")
        quantities = {usage.month: usage.quantity for usage in self.service().usage_ids}
        self.assertEqual(
            quantities,
            {date(2025, 12, 1): 0, date(2026, 10, 1): 0, date(2026, 11, 1): 0},
            "November 2026 is within the months read on 2 January 2027",
        )

    def test_a_month_before_those_read_is_kept(self):
        """Usage older than the months read is not GoDoo's to drop by saying
        nothing of it."""
        self.read("2026-01-01", row(month="2025-12", quantity=9, run=1))
        self.read("2027-01-01")
        self.assertEqual(self.service().usage_ids.quantity, 9)

    def test_companies_keep_their_own(self):
        """Two companies reading the same instance each hold their own
        service and usage."""
        other = self.company_data_2["company"]
        self.read("2026-12-01", row(quantity=4))
        self.read("2026-12-01", row(quantity=7), company=other)
        self.assertEqual(self.service().usage_ids.quantity, 4)
        self.assertEqual(self.service(company=other).usage_ids.quantity, 7)
        self.assertEqual(other.godoo_usage_date, date(2026, 12, 1))
        # The other company reports nothing next time: only its own is zeroed.
        self.read("2026-12-02", company=other)
        self.assertEqual(self.service().usage_ids.quantity, 4)
        self.assertEqual(self.service(company=other).usage_ids.quantity, 0)

    def test_a_service_is_found_by_instance_customer_or_reference(self):
        """Picking a service on a line searches what a user knows it by."""
        self.read("2026-12-01", row(), row(product=STORAGE, run=2))
        for term, expected in (
            ("acme.godoo", 2),
            ("Acme Pty", 2),
            ("GODOO-STORAGE", 1),
            ("Optimised", 1),
            ("nothing-like-it", 0),
        ):
            found = self.Service.name_search(term)
            self.assertEqual(len(found), expected, f"{term!r} found {found}")
        self.assertEqual(
            self.Service.name_search("GODOO-WORKER")[0][1],
            f"acme.godoo.example: {WORKERS['name']}",
        )

import logging

import requests
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import date_utils

_logger = logging.getLogger(__name__)

# The complete months read again each time, so that what GoDoo corrects in a
# month already read is taken in. A correction to an older month is not seen.
USAGE_MONTHS = 12
# GoDoo's API lists at most this many rows a page.
PAGE_SIZE = 100
# Seconds to wait for GoDoo's API before giving up on a page.
TIMEOUT = 30


class GodooService(models.Model):
    """What GoDoo bills the company for one instance: its workers, its
    storage, a runbot. A subscription line linked to it bills the client what
    GoDoo reports the service used, month by month."""

    _name = "godoo.service"
    _description = "GoDoo Service"
    _order = "instance, name"
    _rec_names_search = ["instance", "name", "customer", "code"]

    company_id = fields.Many2one(
        "res.company",
        required=True,
        readonly=True,
        index=True,
        default=lambda self: self.env.company,
    )
    instance_slug = fields.Char(
        required=True,
        readonly=True,
        help="GoDoo's own name for the instance: with the product, what tells "
        "one service from another.",
    )
    product_ref = fields.Integer(
        "GoDoo Product", required=True, readonly=True, help="GoDoo's id of the product."
    )
    instance = fields.Char(readonly=True, help="The instance's address.")
    customer = fields.Char(readonly=True, help="Whose instance GoDoo has it as.")
    code = fields.Char(readonly=True, help="GoDoo's reference of the product.")
    name = fields.Char("Service", required=True, readonly=True)
    rebilled = fields.Boolean(
        default=True,
        help="Untick for a service no client is billed for, such as one of your "
        "own instances: it is then left out of the services still to link.",
    )
    usage_ids = fields.One2many("godoo.usage", "service_id", readonly=True)
    sale_line_ids = fields.One2many(
        "sale.order.line", "godoo_service_id", string="Subscription Lines"
    )
    sale_line_id = fields.Many2one(
        "sale.order.line",
        string="Subscription Line",
        compute="_compute_sale_line_id",
        store=True,
        help="The line of a running subscription that bills the service.",
    )
    order_id = fields.Many2one(related="sale_line_id.order_id", string="Subscription")
    order_partner_id = fields.Many2one(
        related="sale_line_id.order_partner_id", string="Client"
    )
    quantity = fields.Float(
        "Last Month",
        digits="Product Unit of Measure",
        compute="_compute_quantity",
        help="What the service used in the last complete month read from GoDoo.",
    )

    _sql_constraints = [
        (
            "service_unique",
            "unique (company_id, instance_slug, product_ref)",
            "A company has each service of an instance once.",
        )
    ]

    @api.depends(
        "sale_line_ids.state",
        "sale_line_ids.order_id.is_subscription",
        "sale_line_ids.order_id.subscription_management",
        "sale_line_ids.order_id.stage_category",
    )
    def _compute_sale_line_id(self):
        for service in self:
            service.sale_line_id = service.sale_line_ids._godoo_live()[:1]

    @api.depends("usage_ids.quantity_due", "company_id.godoo_usage_date")
    def _compute_quantity(self):
        for service in self:
            month = service.company_id._godoo_usage_month()
            service.quantity = sum(
                usage.quantity_due
                for usage in service.usage_ids
                if usage.month == month
            )

    def name_get(self):
        return [(service.id, f"{service.instance}: {service.name}") for service in self]

    @api.model
    def _sync_all(self):
        """Read the usage of every company that holds an API key and has not
        read it today. A company whose usage cannot be read is logged and
        keeps what it read last, which is all its invoices then bill."""
        today = fields.Date.today()
        companies = (
            self.env["res.company"]
            .sudo()
            .search(
                [
                    ("godoo_api_key", "!=", False),
                    "|",
                    ("godoo_usage_date", "=", False),
                    ("godoo_usage_date", "<", today),
                ]
            )
        )
        for company in companies:
            try:
                with self.env.cr.savepoint():
                    self._sync(company)
            except UserError:
                _logger.exception("GoDoo usage of %s was not read", company.name)

    @api.model
    def _sync(self, company):
        """Read the company's usage from GoDoo and take it in."""
        # The day as Odoo takes it when it decides a subscription is due.
        today = fields.Date.today()
        rows = self._fetch_usage(company, *self._usage_months(today))
        self._import_usage(company, rows, today)

    @api.model
    def _usage_months(self, today):
        """The first and last month read on ``today``, as their first days:
        the complete months read again each time, and the month under way,
        whose services can then be linked before it is billed."""
        month = date_utils.start_of(today, "month")
        return month - relativedelta(months=USAGE_MONTHS), month

    @api.model
    def _fetch_usage(self, company, month_from, month_to):
        """The usage rows GoDoo's API reports for the company between two
        months, every page of them."""
        company = company.sudo()
        if not (company.godoo_api_url and company.godoo_api_key):
            raise UserError(
                _(
                    "Enter the GoDoo API URL and key of %(company)s in the "
                    "Sales settings first.",
                    company=company.name,
                )
            )
        url = company.godoo_api_url.rstrip("/") + "/billing/usage"
        params = {
            "month_from": month_from.strftime("%Y-%m"),
            "month_to": month_to.strftime("%Y-%m"),
            "limit": PAGE_SIZE,
        }
        rows = []
        try:
            with requests.Session() as session:
                session.headers["X-API-Key"] = company.godoo_api_key
                while True:
                    response = session.get(
                        url, params={**params, "offset": len(rows)}, timeout=TIMEOUT
                    )
                    response.raise_for_status()
                    page = response.json()
                    rows += page["items"]
                    if not page["items"] or len(rows) >= page["total"]:
                        return rows
        except (requests.RequestException, ValueError, KeyError) as error:
            raise UserError(
                _("GoDoo's usage could not be read: %(error)s", error=error)
            ) from error

    @api.model
    def _import_usage(self, company, rows, today):
        """Take in the usage ``rows`` GoDoo reported on ``today`` for the
        months read then. A service met for the first time is added, each
        run's month is added or brought up to date, and one GoDoo no longer
        reports is zeroed. The lines billing a service then show what their
        next invoice bills."""
        month_from, month_to = self._usage_months(today)
        Service = self.sudo()
        Usage = self.env["godoo.usage"].sudo()
        services = {
            (service.instance_slug, service.product_ref): service
            for service in Service.search([("company_id", "=", company.id)])
        }
        unreported = {
            (usage.service_id, usage.run, usage.month): usage
            for usage in Usage.search(
                [
                    ("company_id", "=", company.id),
                    ("month", ">=", month_from),
                    ("month", "<=", month_to),
                ]
            )
        }
        described = set()
        for row in rows:
            instance, product = row["instance"], row["product"]
            key = instance["slug"], product["id"]
            if key not in described:
                described.add(key)
                values = {
                    "instance": instance["fqdn"],
                    "customer": (instance["customer"] or {}).get("name"),
                    "code": product["code"],
                    "name": product["name"],
                }
                if key in services:
                    services[key].write(values)
                else:
                    services[key] = Service.create(
                        {
                            "company_id": company.id,
                            "instance_slug": key[0],
                            "product_ref": key[1],
                            **values,
                        }
                    )
            service = services[key]
            month = fields.Date.to_date(row["month"] + "-01")
            values = {
                "quantity": row["quantity"],
                "date_from": row["date_from"],
                "date_to": row["date_to"],
            }
            usage = unreported.pop((service, row["service_id"], month), None)
            if usage:
                usage.write(values)
            else:
                Usage.create(
                    {
                        "service_id": service.id,
                        "run": row["service_id"],
                        "month": month,
                        **values,
                    }
                )
        Usage.concat(*unreported.values()).write({"quantity": 0})
        company.sudo().godoo_usage_date = today
        self.env["sale.order.line"].sudo().search(
            [("godoo_service_id.company_id", "=", company.id)]
        )._godoo_set_quantity()

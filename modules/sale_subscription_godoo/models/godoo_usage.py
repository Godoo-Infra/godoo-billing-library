import calendar

from odoo import _, api, fields, models
from odoo.tools import float_round, format_date


class GodooUsage(models.Model):
    """What one run of a GoDoo service used in one calendar month: a quantity
    over some of the month's days. GoDoo starts another run whenever the
    quantity changes, so a month can hold several for the same service."""

    _name = "godoo.usage"
    _description = "GoDoo Usage"
    _order = "month desc, date_from, id"

    service_id = fields.Many2one(
        "godoo.service", required=True, readonly=True, index=True, ondelete="cascade"
    )
    company_id = fields.Many2one(related="service_id.company_id", store=True)
    run = fields.Integer(
        "GoDoo Run",
        required=True,
        readonly=True,
        help="GoDoo's id of the run of days: with the month, what a later "
        "read brings up to date.",
    )
    month = fields.Date(required=True, readonly=True, help="Its first day.")
    quantity = fields.Integer(
        readonly=True, help="Workers, GB of storage, or a count of the service."
    )
    date_from = fields.Date("From", required=True, readonly=True)
    date_to = fields.Date("To", required=True, readonly=True)
    quantity_due = fields.Float(
        "Usage",
        digits="Product Unit of Measure",
        compute="_compute_quantity_due",
        store=True,
        help="The quantity for the share of the month the run covers.",
    )
    invoiced_ids = fields.One2many(
        "godoo.usage.invoiced", "usage_id", string="Invoice Lines"
    )
    quantity_invoiced = fields.Float(
        "Invoiced",
        digits="Product Unit of Measure",
        compute="_compute_quantity_invoiced",
        help="What invoices to the client already bill of it.",
    )

    _sql_constraints = [
        (
            "run_month_unique",
            "unique (service_id, run, month)",
            "A run's usage is held once a month.",
        )
    ]

    @api.depends("quantity", "date_from", "date_to", "month")
    def _compute_quantity_due(self):
        precision = self.env["decimal.precision"].precision_get(
            "Product Unit of Measure"
        )
        for usage in self:
            days, month_days = usage._days()
            usage.quantity_due = float_round(
                usage.quantity * days / month_days, precision_digits=precision
            )

    @api.depends(
        "invoiced_ids.quantity",
        "invoiced_ids.invoice_line_id.parent_state",
        "invoiced_ids.invoice_line_id.move_id.payment_state",
    )
    def _compute_quantity_invoiced(self):
        # Read as superuser: what is invoiced does not depend on which
        # invoices the user may open.
        for usage in self.sudo():
            usage.quantity_invoiced = sum(
                usage.invoiced_ids._billing().mapped("quantity")
            )

    def _days(self):
        """The days of its month the run covers, and the days in that month."""
        self.ensure_one()
        return (
            (self.date_to - self.date_from).days + 1,
            calendar.monthrange(self.month.year, self.month.month)[1],
        )

    def _invoice_text(self, quantity):
        """How an invoice line names the ``quantity`` it bills of this usage,
        in the language of the context: the month and what was used in it, or
        what corrects a month already invoiced."""
        self.ensure_one()
        month = format_date(self.env, self.month, date_format="MMMM y")
        if self.quantity_invoiced:
            digits = self.env["decimal.precision"].precision_get(
                "Product Unit of Measure"
            )
            return _(
                "%(month)s corrected: %(quantity)s",
                month=month,
                quantity=f"{quantity:+.{digits}f}",
            )
        days, month_days = self._days()
        if days == month_days:
            return _("%(month)s: %(quantity)s", month=month, quantity=self.quantity)
        return _(
            "%(month)s: %(quantity)s for %(days)s of %(month_days)s days, "
            "%(first)s to %(last)s",
            month=month,
            quantity=self.quantity,
            days=days,
            month_days=month_days,
            first=format_date(self.env, self.date_from),
            last=format_date(self.env, self.date_to),
        )


class GodooUsageInvoiced(models.Model):
    """The part of a month's usage that one invoice line bills. It goes with
    the line, so usage on a deleted draft invoice is billed by the next one."""

    _name = "godoo.usage.invoiced"
    _description = "GoDoo Usage Invoiced"

    usage_id = fields.Many2one(
        "godoo.usage", required=True, index=True, ondelete="restrict"
    )
    invoice_line_id = fields.Many2one(
        "account.move.line", required=True, index=True, ondelete="cascade"
    )
    quantity = fields.Float(required=True, digits="Product Unit of Measure")

    def _billing(self):
        """Those among these that still bill their usage: a cancelled invoice
        bills nothing, nor does one credited in full."""
        return self.filtered(
            lambda invoiced: (
                invoiced.invoice_line_id.parent_state != "cancel"
                and invoiced.invoice_line_id.move_id.payment_state != "reversed"
            )
        )

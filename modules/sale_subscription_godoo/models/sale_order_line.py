from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tools import date_utils, float_compare, float_is_zero, float_round


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    godoo_service_id = fields.Many2one(
        "godoo.service",
        string="GoDoo Service",
        copy=False,
        check_company=True,
        index="btree_not_null",
        ondelete="restrict",
        help="The service of a GoDoo instance this line bills. Its quantity "
        "then follows what GoDoo reports the service used: each invoice bills "
        "the month before its period, a part month by the day, with what has "
        "since changed in a month already invoiced.",
    )
    godoo_usage_start = fields.Date(
        "GoDoo Usage From",
        compute="_compute_godoo_usage_start",
        store=True,
        readonly=False,
        copy=False,
        help="The first month of usage this line bills, as its first day. "
        "Earlier months are taken as billed some other way.",
    )

    @api.depends("godoo_service_id")
    def _compute_godoo_usage_start(self):
        for line in self:
            line.godoo_usage_start = (
                date_utils.start_of(line._godoo_next_invoice_date(), "month")
                - relativedelta(months=1)
                if line.godoo_service_id
                else False
            )

    @api.constrains("godoo_service_id", "product_id")
    def _check_godoo_service(self):
        for line in self.filtered("godoo_service_id"):
            product = line.product_id
            if not (product.recurring_invoice and product.invoice_policy == "order"):
                raise ValidationError(
                    _(
                        "%(service)s can only be billed on a recurring product "
                        "invoiced on ordered quantities, which "
                        "%(product)s is not.",
                        service=line.godoo_service_id.display_name,
                        product=product.display_name,
                    )
                )
            other = line._godoo_billed_elsewhere()
            if other:
                raise ValidationError(
                    _(
                        "%(service)s is already billed on %(order)s.",
                        service=line.godoo_service_id.display_name,
                        order=other.order_id.display_name,
                    )
                )

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.filtered("godoo_service_id")._godoo_set_quantity()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if {"godoo_service_id", "godoo_usage_start"} & vals.keys():
            self.filtered("godoo_service_id")._godoo_set_quantity()
        return res

    def _prepare_invoice_line(self, **optional_values):
        res = super()._prepare_invoice_line(**optional_values)
        if (
            not self.godoo_service_id
            or self.temporal_type != "subscription"
            or self.order_id.subscription_management == "upsell"
        ):
            return res
        precision = self.env["decimal.precision"].precision_get(
            "Product Unit of Measure"
        )
        billed = [
            (usage, usage.quantity_due - usage.quantity_invoiced)
            for usage in self._godoo_usage(self._godoo_invoice_month()).sorted(
                lambda usage: (usage.month, usage.date_from, usage.id)
            )
        ]
        billed = [
            (usage, quantity)
            for usage, quantity in billed
            if not float_is_zero(quantity, precision_digits=precision)
        ]
        # Worded for the client, as Odoo words the rest of the invoice.
        lang = self.order_id.partner_id.lang
        res.update(
            quantity=float_round(
                sum(quantity for _usage, quantity in billed),
                precision_digits=precision,
            ),
            # In place of Odoo's invoicing period, which is the coming one:
            # the months the usage billed is from.
            name="\n".join(
                [
                    self.name,
                    *(
                        usage.with_context(lang=lang)._invoice_text(quantity)
                        for usage, quantity in billed
                    ),
                ]
            ),
            godoo_usage_invoiced_ids=[
                Command.create({"usage_id": usage.id, "quantity": quantity})
                for usage, quantity in billed
            ],
        )
        return res

    def _get_renew_upsell_values(self, subscription_management, period_end=None):
        order_lines = super()._get_renew_upsell_values(
            subscription_management, period_end=period_end
        )
        # A renewal goes on billing what its subscription billed. An upsell
        # adds to its subscription's quantities, which usage sets here.
        if subscription_management == "renew":
            for _command, _id, values in order_lines:
                parent = self.browse(values.get("parent_line_id"))
                if parent.godoo_service_id:
                    values.update(
                        godoo_service_id=parent.godoo_service_id.id,
                        godoo_usage_start=parent.godoo_usage_start,
                    )
        return order_lines

    def _godoo_billed_elsewhere(self):
        """The line, if any, that already bills this line's service: another
        line of its order, or a line of another order neither cancelled nor
        closed. A renewal and the subscription it takes over from, which is
        locked when the renewal is confirmed and closed later, both hold the
        link meanwhile."""
        self.ensure_one()
        order = self.order_id
        # Whichever orders the user may see: a service is billed once.
        others = self.sudo().search(
            [
                ("godoo_service_id", "=", self.godoo_service_id.id),
                ("id", "!=", self.id),
            ]
        )
        return others.filtered(
            lambda other: (
                other.order_id == order
                or not (
                    other.state == "cancel"
                    or other.order_id.stage_category == "closed"
                    or other.order_id.subscription_id == order
                    or other.order_id == order.subscription_id
                )
            )
        )[:1]

    def _godoo_live(self):
        """The lines among these of subscriptions being invoiced: confirmed,
        not closed, not an upsell, which only adds to its subscription, and
        not locked, as Odoo leaves a subscription whose renewal is confirmed."""
        return self.filtered(
            lambda line: (
                line.state == "sale"
                and line.order_id.is_subscription
                and line.order_id.subscription_management != "upsell"
                and line.order_id.stage_category in ("progress", "paused")
            )
        )

    def _godoo_next_invoice_date(self):
        """The first day of the period the line's subscription invoices next.
        A quotation has none yet: it is taken to start today."""
        self.ensure_one()
        order = self.order_id
        return order.next_invoice_date or order.start_date or fields.Date.today()

    def _godoo_invoice_month(self):
        """The last month of usage the line's next invoice bills, as its first
        day: the month before the period invoiced begins, or an earlier one
        while usage has not been read since. False before the first read."""
        self.ensure_one()
        read = self.company_id._godoo_usage_month()
        return read and min(
            read,
            date_utils.start_of(self._godoo_next_invoice_date(), "month")
            - relativedelta(months=1),
        )

    def _godoo_usage(self, month):
        """The usage the line bills up to ``month``: its service's, from the
        month the line starts billing it."""
        self.ensure_one()
        start = self.godoo_usage_start
        usages = self.godoo_service_id.sudo().usage_ids
        if not (start and month):
            return usages.browse()
        return usages.filtered(lambda usage: start <= usage.month <= month)

    def _godoo_set_quantity(self):
        """Show on the lines what their next invoice bills: what GoDoo reports
        for the month before its period, with any earlier month's usage not
        invoiced yet. A line with no month to bill yet keeps its quantity, as
        does one of a locked, cancelled or closed order."""
        precision = self.env["decimal.precision"].precision_get(
            "Product Unit of Measure"
        )
        for line in self:
            month = line._godoo_invoice_month()
            if (
                not line.godoo_usage_start
                or not month
                or month < line.godoo_usage_start
                or line.state in ("done", "cancel")
                or line.order_id.stage_category == "closed"
            ):
                continue
            quantity = float_round(
                sum(
                    usage.quantity_due
                    - (usage.quantity_invoiced if usage.month < month else 0.0)
                    for usage in line._godoo_usage(month)
                ),
                precision_digits=precision,
            )
            if float_compare(
                line.product_uom_qty, quantity, precision_digits=precision
            ):
                # The price and discount are the line's own: left out, Odoo
                # works them out again from the pricelist for the quantity.
                line.write(
                    {
                        "product_uom_qty": quantity,
                        "price_unit": line.price_unit,
                        "discount": line.discount,
                    }
                )

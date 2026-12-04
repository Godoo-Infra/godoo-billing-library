from odoo import fields, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    godoo_usage_invoiced_ids = fields.One2many(
        "godoo.usage.invoiced",
        "invoice_line_id",
        string="GoDoo Usage Invoiced",
        help="The usage this line bills, month by month. Deleting the line "
        "leaves that usage to the subscription's next invoice.",
    )

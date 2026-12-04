from dateutil.relativedelta import relativedelta

from odoo import fields, models
from odoo.tools import date_utils


class ResCompany(models.Model):
    _inherit = "res.company"

    godoo_api_url = fields.Char(
        "GoDoo API URL", default="https://controller.godoo.me/api/v1"
    )
    godoo_api_key = fields.Char("GoDoo API Key", groups="base.group_system")
    godoo_usage_date = fields.Date(
        "GoDoo Usage Read On",
        readonly=True,
        help="The day usage was last read from GoDoo. Subscriptions bill the "
        "months that were complete by then.",
    )

    def _godoo_usage_month(self):
        """The first day of the last month that was complete when usage was
        last read from GoDoo: usage is billed up to that month. False before
        the first read."""
        self.ensure_one()
        return self.godoo_usage_date and date_utils.start_of(
            self.godoo_usage_date, "month"
        ) - relativedelta(months=1)

from odoo import api, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    @api.model
    def _cron_recurring_create_invoice(self):
        # Usage is read first, so that the invoices drafted now bill the month
        # that has just ended.
        self.env["godoo.service"]._sync_all()
        return super()._cron_recurring_create_invoice()

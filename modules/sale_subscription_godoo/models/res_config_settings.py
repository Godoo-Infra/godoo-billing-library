from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    godoo_api_url = fields.Char(related="company_id.godoo_api_url", readonly=False)
    godoo_api_key = fields.Char(related="company_id.godoo_api_key", readonly=False)
    godoo_usage_date = fields.Date(related="company_id.godoo_usage_date")

    def action_godoo_sync(self):
        """Read the company's usage from GoDoo now, and show its services."""
        self.env["godoo.service"]._sync(self.company_id)
        return self.env["ir.actions.act_window"]._for_xml_id(
            "sale_subscription_godoo.godoo_service_action"
        )

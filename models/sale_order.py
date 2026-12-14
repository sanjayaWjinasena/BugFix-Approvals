"""Sales / Repair / Project approval limits on quotation Confirm (row 37).

The quotation type (BugFix-Sales ``quotation_type``) picks the user's limit:
"Repair" -> Repair Approval Limit (helpdesk / field-service repair quotations),
"Project" -> Project Approval Limit, anything else ("Sales" or empty) ->
Sales Approval Limit. The order total is converted to the company currency at
the rate of the order date. The other Sales approvals (margin, credit limit,
bank guarantee, ...) are separate Studio approvals and still apply.

Calls made as superuser are not limited: the customer's portal "Accept & Sign"
confirms the quotation with sudo (Fix-repair decides what happens there).
"""

from odoo import models

QUOTATION_TYPE_APPROVAL = {"Repair": "repair", "Project": "project"}


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _jin_approval_type(self):
        self.ensure_one()
        qtype = self["quotation_type"] if "quotation_type" in self._fields else False
        return QUOTATION_TYPE_APPROVAL.get(qtype, "sale")

    def _jin_approval_amount(self):
        """The order total in the company currency at the order date's rate."""
        self.ensure_one()
        return self.env["res.users"]._jin_amount_in_company_currency(
            self.amount_total,
            self.currency_id,
            self.company_id or self.env.company,
            self.date_order,
        )

    def _jin_check_approval_limit(self):
        if self.env.su:
            return
        for order in self.filtered(lambda o: o.state in ("draft", "sent")):
            self.env.user._jin_check_approval(
                order._jin_approval_type(),
                order._jin_approval_amount(),
                order.company_id or self.env.company,
                order.display_name,
            )

    def action_confirm(self):
        self._jin_check_approval_limit()
        return super().action_confirm()

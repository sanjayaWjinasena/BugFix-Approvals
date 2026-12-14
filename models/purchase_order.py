"""PO approval by the user's PO Approval Limit (bug sheet row 37).

Replaces the Studio approval rules 89 / 90 / 98 (fixed 500,000 split by two
groups, compared in the PO's own currency). The limit joins Odoo's own
double-validation check (``_approval_allowed``), so:

- Confirm Order by a user whose limit covers the PO total: confirmed as before
  (Odoo's two-step setting of the company still applies on top).
- Confirm Order by a user whose limit does not cover it: the PO goes to
  "To Approve" and the chatter says why; a user with a high enough limit then
  clicks Approve Order.
- Approve Order by a user whose limit does not cover it: refused with a message
  naming the limit and the PO total.

The total is converted to the company currency at the rate of the order date.
Calls made as superuser (sudo / system flows) are not limited.
"""

from odoo import _, models
from odoo.tools import format_amount


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def _jin_approval_amount(self):
        """The PO total in the company currency at the order date's rate."""
        self.ensure_one()
        return self.env["res.users"]._jin_amount_in_company_currency(
            self.amount_total,
            self.currency_id,
            self.company_id or self.env.company,
            self.date_order,
        )

    def _jin_approval_limit_ok(self):
        self.ensure_one()
        return self.env.su or self.env.user._jin_can_approve(
            "purchase", self._jin_approval_amount()
        )

    def _jin_check_approval_limit(self):
        if self.env.su:
            return
        for order in self:
            self.env.user._jin_check_approval(
                "purchase",
                order._jin_approval_amount(),
                order.company_id or self.env.company,
                order.display_name,
            )

    def _approval_allowed(self):
        return super()._approval_allowed() and self._jin_approval_limit_ok()

    def _check_approval_allowed(self):
        # Odoo calls this when a PO is written to "purchase" / "done": name the
        # limit instead of Odoo's "Only a purchase manager can approve ...".
        self._jin_check_approval_limit()
        return super()._check_approval_allowed()

    def button_approve(self, force=False):
        self.filtered(lambda o: o.state == "to approve")._jin_check_approval_limit()
        return super().button_approve(force=force)

    def button_confirm(self):
        over_limit = self.filtered(
            lambda o: o.state in ("draft", "sent") and not o._jin_approval_limit_ok()
        )
        result = super().button_confirm()
        for order in over_limit.filtered(lambda o: o.state == "to approve"):
            company = order.company_id or self.env.company
            order.message_post(
                body=_(
                    "Waiting for approval: %(amount)s is above the PO approval "
                    "limit of %(user)s (%(limit)s).",
                    amount=format_amount(
                        self.env, order._jin_approval_amount(), company.currency_id
                    ),
                    user=self.env.user.name,
                    limit=format_amount(
                        self.env,
                        self.env.user.sudo().purchase_approval_limit,
                        company.currency_id,
                    ),
                )
            )
        return result

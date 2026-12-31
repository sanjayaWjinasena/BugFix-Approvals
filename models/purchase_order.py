"""PO approval by the user's PO Approval Limit (bug sheet row 37).

Replaces the Studio approval rules 89 / 90 / 98 (fixed 500,000 split by two
groups, compared in the PO's own currency). The limit joins Odoo's own
double-validation check (``_approval_allowed``), so:

- Confirm Order by a user whose limit covers the PO total: confirmed as before
  (Odoo's two-step setting of the company still applies on top).
- Confirm Order by a user whose limit does not cover it: the PO goes to
  "To Approve" and the chatter says why; a user with a high enough limit then
  clicks Approve Order.
- Approve Order is shown on every PO waiting for approval (bug sheet row 24;
  it used to be hidden from users who could not approve, so they were stuck).
  Approve Order by a user whose limit does not cover it is refused with
  "You are not allowed to approve this Purchase Order.", the PO value in LKR
  (an import PO converted at the order date's rate) and the user's limit.
  ``jin_can_approve`` still says whether the current user can approve.
- When Odoo's two-step approval (Purchase settings > Order Approval) is what
  stops the user, Confirm Order says so in the chatter and Approve Order is
  refused with that reason, instead of Odoo doing nothing.

The total is converted to the company currency at the rate of the order date.
Calls made as superuser (sudo / system flows) are not limited.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_amount


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    jin_can_approve = fields.Boolean(
        string="I Can Approve",
        compute="_compute_jin_can_approve",
        help="The current user can approve this PO: the PO total, in the company "
        "currency at the order date's rate, is within their PO Approval Limit, "
        "and the company's two-step approval (Purchase settings > Order "
        "Approval) does not require a Purchase Manager they are not.",
    )

    @api.depends(
        "amount_total",
        "currency_id",
        "date_order",
        "company_id",
        "company_id.po_double_validation",
        "company_id.po_double_validation_amount",
    )
    @api.depends_context("uid")
    def _compute_jin_can_approve(self):
        for order in self:
            order.jin_can_approve = (
                order._jin_approval_limit_ok() and not order._jin_two_step_blocks()
            )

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

    def _jin_not_allowed_message(self):
        """Bug sheet row 24: the PO value in the company currency (LKR), the
        user's PO approval limit, and the refusal."""
        self.ensure_one()
        company = self.company_id or self.env.company
        currency = company.currency_id
        user = self.env.user.sudo()
        value = format_amount(self.env, self._jin_approval_amount(), currency)
        if self.currency_id and self.currency_id != currency:
            # import PO: show the order currency amount it was converted from
            value = _(
                "%(value)s (%(original)s at the rate of the order date)",
                value=value,
                original=format_amount(self.env, self.amount_total, self.currency_id),
            )
        return _(
            "You are not allowed to approve this Purchase Order.\n\n"
            "%(order)s value: %(value)s\n"
            "Your maximum PO approval amount: %(limit)s",
            order=self.display_name,
            value=value,
            limit=format_amount(self.env, user.purchase_approval_limit, currency),
        )

    def _jin_check_approval_limit(self):
        if self.env.su:
            return
        for order in self:
            if not order._jin_approval_limit_ok():
                raise UserError(order._jin_not_allowed_message())

    def _jin_two_step_blocks(self):
        """Whether Odoo's own two-step approval stops the current user (the
        PO limit aside): the company asks for a Purchase Manager above its
        Order Approval amount and the user is not one."""
        self.ensure_one()
        return not self.with_context(jin_skip_approval_limit=True)._approval_allowed()

    def _jin_two_step_message(self):
        self.ensure_one()
        company = self.company_id or self.env.company
        return _(
            "%(order)s (%(amount)s) needs a Purchase Manager's approval: it is "
            "not below the two-step approval amount of %(company)s (%(minimum)s, "
            "Purchase > Configuration > Settings > Order Approval). Ask a user "
            "with the Purchase / Administrator right to click Approve Order, or "
            "change that setting.",
            order=self.display_name,
            amount=format_amount(self.env, self.amount_total, self.currency_id),
            company=company.name,
            minimum=format_amount(
                self.env, company.po_double_validation_amount, company.currency_id
            ),
        )

    def _approval_allowed(self):
        allowed = super()._approval_allowed()
        if self.env.context.get("jin_skip_approval_limit"):
            return allowed
        return allowed and self._jin_approval_limit_ok()

    def _check_approval_allowed(self):
        # Odoo calls this when a PO is written to "purchase" / "done": name the
        # limit instead of Odoo's "Only a purchase manager can approve ...".
        self._jin_check_approval_limit()
        return super()._check_approval_allowed()

    def button_approve(self, force=False):
        to_approve = self.filtered(lambda o: o.state == "to approve")
        to_approve._jin_check_approval_limit()
        if not self.env.su:
            # Odoo skips such an order silently; say why instead.
            for order in to_approve:
                if order._jin_two_step_blocks():
                    raise UserError(order._jin_two_step_message())
        return super().button_approve(force=force)

    def button_confirm(self):
        confirming = self.filtered(lambda o: o.state in ("draft", "sent"))
        over_limit = confirming.filtered(lambda o: not o._jin_approval_limit_ok())
        result = super().button_confirm()
        for order in confirming.filtered(lambda o: o.state == "to approve"):
            company = order.company_id or self.env.company
            if order in over_limit:
                order.message_post(
                    body=_(
                        "Waiting for approval: %(amount)s is above the PO approval "
                        "limit of %(user)s (%(limit)s). A user whose PO Approval "
                        "Limit covers it has to click Approve Order.",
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
            elif order._jin_two_step_blocks():
                order.message_post(
                    body=_("Waiting for approval: %s", order._jin_two_step_message())
                )
        return result

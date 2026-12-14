"""Approval limits per user (bug sheet row 37).

Every user has one limit per document type, in the company currency (LKR):
Sales, PO, Repair and Project. The limit is the highest document total the
user may approve, inclusive. 0 (the default) means the user may approve
nothing of that type. Odoo stores an empty amount as 0, so "unlimited" is a
separate checkbox per type; when it is ticked the amount is ignored.

Documents in another currency are converted to the company currency at the
rate of the document's date before they are compared with the limit.
"""

import logging

from odoo import _, _lt, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, format_amount

_logger = logging.getLogger(__name__)

MODULE = "BugFix-Approvals"

# doc_type -> label used in the limit messages
APPROVAL_TYPES = {
    "sale": _lt("Sales"),
    "purchase": _lt("PO"),
    "repair": _lt("Repair"),
    "project": _lt("Project"),
}

# PO limit given to the members of the old "PO Amount <= 500,000" group
PO_GROUP_LIMIT = 500000.0


class ResUsers(models.Model):
    _inherit = "res.users"

    approval_currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        string="Approval Currency",
    )
    sale_approval_limit = fields.Monetary(
        string="Sales Approval Limit",
        currency_field="approval_currency_id",
        help="Highest Sales quotation total (company currency) this user may "
        "confirm. 0 = the user may not confirm any.",
    )
    sale_approval_unlimited = fields.Boolean(
        string="Unlimited Sales Approval",
        help="The user may confirm Sales quotations of any amount.",
    )
    purchase_approval_limit = fields.Monetary(
        string="PO Approval Limit",
        currency_field="approval_currency_id",
        help="Highest purchase order total (company currency) this user may "
        "confirm or approve. 0 = the user may not approve any.",
    )
    purchase_approval_unlimited = fields.Boolean(
        string="Unlimited PO Approval",
        help="The user may confirm or approve purchase orders of any amount.",
    )
    repair_approval_limit = fields.Monetary(
        string="Repair Approval Limit",
        currency_field="approval_currency_id",
        help="Highest Repair quotation total (company currency) this user may "
        "confirm. 0 = the user may not confirm any.",
    )
    repair_approval_unlimited = fields.Boolean(
        string="Unlimited Repair Approval",
        help="The user may confirm Repair quotations of any amount.",
    )
    project_approval_limit = fields.Monetary(
        string="Project Approval Limit",
        currency_field="approval_currency_id",
        help="Highest Project quotation total (company currency) this user may "
        "confirm. 0 = the user may not confirm any.",
    )
    project_approval_unlimited = fields.Boolean(
        string="Unlimited Project Approval",
        help="The user may confirm Project quotations of any amount.",
    )

    @api.model
    def _jin_amount_in_company_currency(self, amount, currency, company, date=None):
        """``amount`` in ``currency`` converted to ``company``'s currency at the
        rate of ``date`` (a date or datetime; today when empty)."""
        company = company or self.env.company
        target = company.currency_id
        if not currency or currency == target:
            return amount
        date = fields.Date.to_date(date) or fields.Date.context_today(self)
        return currency._convert(amount, target, company, date)

    def _jin_can_approve(self, doc_type, amount):
        """Whether this user may approve a ``doc_type`` document of ``amount``
        (already in the company currency)."""
        self.ensure_one()
        if doc_type not in APPROVAL_TYPES:
            raise ValueError(f"Unknown approval type {doc_type!r}")
        user = self.sudo()
        if user[f"{doc_type}_approval_unlimited"]:
            return True
        limit = user[f"{doc_type}_approval_limit"]
        rounding = user.approval_currency_id.rounding or 0.01
        if float_compare(limit, 0.0, precision_rounding=rounding) <= 0:
            return False
        return float_compare(amount, limit, precision_rounding=rounding) <= 0

    def _jin_approval_limit_message(self, doc_type, amount, company, document):
        self.ensure_one()
        currency = (company or self.env.company).currency_id
        return _(
            "Your %(type)s approval limit is %(limit)s; %(document)s is "
            "%(amount)s. A user with a %(type)s approval limit of at least "
            "%(amount)s has to approve it.",
            type=APPROVAL_TYPES[doc_type],
            limit=format_amount(
                self.env, self.sudo()[f"{doc_type}_approval_limit"], currency
            ),
            document=document,
            amount=format_amount(self.env, amount, currency),
        )

    def _jin_check_approval(self, doc_type, amount, company, document):
        """Raise a UserError when this user may not approve the document."""
        self.ensure_one()
        if not self._jin_can_approve(doc_type, amount):
            raise UserError(
                self._jin_approval_limit_message(doc_type, amount, company, document)
            )

    @api.model
    def _jin_init_approval_limits(self):
        """Keep today's behaviour when the limits are introduced.

        Sales, Repair and Project quotations had no approval by amount, so
        every internal user gets "unlimited" for them. POs were approved by
        two groups: "PO Amount > 500,000" -> unlimited, "PO Amount <= 500,000"
        -> 500,000, everyone else keeps 0 (could not approve, as before).
        """
        users = self.with_context(active_test=False).search([("share", "=", False)])
        users.write(
            {
                "sale_approval_unlimited": True,
                "repair_approval_unlimited": True,
                "project_approval_unlimited": True,
            }
        )
        _logger.info(
            "Approval limits: Sales/Repair/Project set to unlimited for %s "
            "internal users: %s",
            len(users),
            users.mapped("login"),
        )
        big = self.env.ref(
            f"{MODULE}.group_jin_po_approvers_po_amount_2", raise_if_not_found=False
        )
        small = self.env.ref(
            f"{MODULE}.group_jin_po_approvers_po_amount", raise_if_not_found=False
        )
        none = self.browse()
        big_users = (big.with_context(active_test=False).users & users) if big else none
        small_users = (
            (small.with_context(active_test=False).users & users) - big_users
            if small
            else none
        )
        big_users.write({"purchase_approval_unlimited": True})
        small_users.write({"purchase_approval_limit": PO_GROUP_LIMIT})
        _logger.info(
            "Approval limits: PO unlimited (group PO Amount > 500,000): %s",
            big_users.mapped("login"),
        )
        _logger.info(
            "Approval limits: PO limit %s (group PO Amount <= 500,000): %s",
            PO_GROUP_LIMIT,
            small_users.mapped("login"),
        )
        _logger.info(
            "Approval limits: PO limit 0 (no PO approver group): %s",
            (users - big_users - small_users).mapped("login"),
        )

"""Approval limits per user (bug sheet row 37)."""

from datetime import date, datetime

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestApprovalLimits(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.po_double_validation = "one_step"
        # Odoo rate = units of the currency for one unit of the company currency:
        # 1 JTC = 100 company currency in January, 200 from June.
        cls.foreign = cls.env["res.currency"].create(
            {
                "name": "JTC",
                "symbol": "J$",
                "rate_ids": [
                    Command.create({"name": "2026-01-01", "rate": 0.01}),
                    Command.create({"name": "2026-06-01", "rate": 0.005}),
                ],
            }
        )
        cls.user = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Approval Limit Tester",
                    "login": "approval_limit_tester",
                    "company_id": cls.company.id,
                    "company_ids": [Command.set(cls.company.ids)],
                    "groups_id": [
                        Command.set(
                            [
                                cls.env.ref("base.group_user").id,
                                cls.env.ref("purchase.group_purchase_user").id,
                                cls.env.ref("sales_team.group_sale_salesman").id,
                            ]
                        )
                    ],
                }
            )
        )
        cls.partner = cls.env["res.partner"].create({"name": "Limit Partner"})
        cls.product = cls.env["product.product"].create(
            {"name": "Limit Product", "type": "consu"}
        )

    def _po(self, price, when):
        return self.env["purchase.order"].create(
            {
                "partner_id": self.partner.id,
                "currency_id": self.foreign.id,
                "date_order": when,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_qty": 1,
                            "price_unit": price,
                            "taxes_id": [Command.clear()],
                        }
                    )
                ],
            }
        )

    def test_new_user_defaults_to_no_approval(self):
        for doc_type in ("sale", "purchase", "repair", "project"):
            self.assertFalse(self.user[f"{doc_type}_approval_unlimited"])
            self.assertEqual(self.user[f"{doc_type}_approval_limit"], 0.0)
            self.assertFalse(self.user._jin_can_approve(doc_type, 1.0))
            # 0 is a limit of 0, not "empty": nothing may be approved
            self.assertFalse(self.user._jin_can_approve(doc_type, 0.0))

    def test_limit_is_inclusive(self):
        self.user.sale_approval_limit = 1000.0
        self.assertTrue(self.user._jin_can_approve("sale", 999.0))
        self.assertTrue(self.user._jin_can_approve("sale", 1000.0))
        self.assertFalse(self.user._jin_can_approve("sale", 1000.5))
        # each type has its own limit
        self.assertFalse(self.user._jin_can_approve("purchase", 10.0))

    def test_unlimited_ignores_amount(self):
        self.user.write({"project_approval_unlimited": True})
        self.assertTrue(self.user._jin_can_approve("project", 1e12))

    def test_check_raises_with_limit_message(self):
        with self.assertRaisesRegex(UserError, "Repair approval limit"):
            self.user._jin_check_approval("repair", 10.0, self.company, "SO-TEST")

    def test_conversion_uses_document_date_rate(self):
        convert = self.env["res.users"]._jin_amount_in_company_currency
        self.assertAlmostEqual(
            convert(1000.0, self.foreign, self.company, date(2026, 1, 15)), 100000.0
        )
        self.assertAlmostEqual(
            convert(1000.0, self.foreign, self.company, datetime(2026, 6, 15, 10)),
            200000.0,
        )
        self.assertEqual(
            convert(1000.0, self.company.currency_id, self.company, None), 1000.0
        )

    def test_po_limit_on_confirm_and_approve(self):
        # 1,000 JTC in June = 200,000 in the company currency
        po = self._po(1000.0, datetime(2026, 6, 15, 10))
        self.user.purchase_approval_limit = 150000.0
        self.assertFalse(po.with_user(self.user)._approval_allowed())
        po.write({"state": "to approve"})
        with self.assertRaisesRegex(
            UserError, "You are not allowed to approve this Purchase Order"
        ) as err:
            po.with_user(self.user).button_approve()
        # row 24: PO value in the company currency, the order-currency amount it
        # came from, and the user's limit
        message = str(err.exception)
        self.assertIn("200,000.00", message)
        self.assertIn("1,000.00", message)
        self.assertIn("150,000.00", message)
        self.assertEqual(po.state, "to approve")
        # in January the same PO is 100,000: within the limit
        po.date_order = datetime(2026, 1, 15, 10)
        self.assertTrue(po.with_user(self.user)._approval_allowed())
        po.date_order = datetime(2026, 6, 15, 10)
        self.user.purchase_approval_unlimited = True
        self.assertTrue(po.with_user(self.user)._approval_allowed())
        po.with_user(self.user).button_approve()
        self.assertIn(po.state, ("purchase", "done"))

    def test_po_jin_can_approve_per_user(self):
        # 1,000 JTC in June = 200,000 in the company currency
        po = self._po(1000.0, datetime(2026, 6, 15, 10))
        other = self.user.copy(
            {"name": "Approval Limit Tester 2", "login": "approval_limit_tester_2"}
        )
        # limit 0: may approve nothing, so no Approve Order button
        self.assertFalse(po.with_user(self.user).jin_can_approve)
        self.user.purchase_approval_limit = 150000.0
        other.purchase_approval_limit = 250000.0
        # same PO, different users: computed for the current user
        self.assertFalse(po.with_user(self.user).jin_can_approve)
        self.assertTrue(po.with_user(other).jin_can_approve)
        # the limit is inclusive
        self.user.purchase_approval_limit = 200000.0
        po.invalidate_recordset(["jin_can_approve"])
        self.assertTrue(po.with_user(self.user).jin_can_approve)
        # the order date's rate: in January the PO is 100,000
        other.purchase_approval_limit = 120000.0
        po.date_order = datetime(2026, 1, 15, 10)
        self.assertTrue(po.with_user(other).jin_can_approve)
        po.date_order = datetime(2026, 6, 15, 10)
        self.assertFalse(po.with_user(other).jin_can_approve)
        other.purchase_approval_unlimited = True
        po.invalidate_recordset(["jin_can_approve"])
        self.assertTrue(po.with_user(other).jin_can_approve)

    def test_po_jin_can_approve_two_step(self):
        # within the PO limit, but above the company's two-step amount: only a
        # Purchase Manager can approve, so only a manager sees Approve Order
        po = self._po(1000.0, datetime(2026, 6, 15, 10))
        self.user.purchase_approval_unlimited = True
        self.assertTrue(po.with_user(self.user).jin_can_approve)
        self.company.write(
            {"po_double_validation": "two_step", "po_double_validation_amount": 5000.0}
        )
        po.invalidate_recordset(["jin_can_approve"])
        self.assertFalse(po.with_user(self.user).jin_can_approve)
        self.user.groups_id = [
            Command.link(self.env.ref("purchase.group_purchase_manager").id)
        ]
        po.invalidate_recordset(["jin_can_approve"])
        self.assertTrue(po.with_user(self.user).jin_can_approve)
        # a manager still needs a PO limit that covers the total
        self.user.write(
            {"purchase_approval_unlimited": False, "purchase_approval_limit": 1000.0}
        )
        po.invalidate_recordset(["jin_can_approve"])
        self.assertFalse(po.with_user(self.user).jin_can_approve)

    def test_po_two_step_approval_is_explained(self):
        # within the PO limit, but above the company's two-step amount and not a
        # Purchase Manager: Odoo would skip the order silently
        po = self._po(1000.0, datetime(2026, 6, 15, 10))
        self.user.purchase_approval_unlimited = True
        self.company.write(
            {"po_double_validation": "two_step", "po_double_validation_amount": 5000.0}
        )
        po.with_user(self.user).button_confirm()
        self.assertEqual(po.state, "to approve")
        self.assertTrue(
            any("two-step approval amount" in m.body for m in po.message_ids)
        )
        with self.assertRaisesRegex(UserError, "needs a Purchase Manager"):
            po.with_user(self.user).button_approve()
        self.assertEqual(po.state, "to approve")
        self.user.groups_id = [
            Command.link(self.env.ref("purchase.group_purchase_manager").id)
        ]
        po.with_user(self.user).button_approve()
        self.assertIn(po.state, ("purchase", "done"))

    def test_so_limit_by_quotation_type(self):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "product_uom_qty": 1,
                            "price_unit": 500.0,
                            "tax_id": [Command.clear()],
                        }
                    )
                ],
            }
        )
        self.assertEqual(order._jin_approval_type(), "sale")
        with self.assertRaisesRegex(UserError, "Sales approval limit"):
            order.with_user(self.user)._jin_check_approval_limit()
        self.user.sale_approval_limit = 500.0
        order.with_user(self.user)._jin_check_approval_limit()
        if "quotation_type" in order._fields:
            order.quotation_type = "Repair"
            self.assertEqual(order._jin_approval_type(), "repair")
            with self.assertRaisesRegex(UserError, "Repair approval limit"):
                order.with_user(self.user)._jin_check_approval_limit()
            order.quotation_type = "Project"
            self.assertEqual(order._jin_approval_type(), "project")
        # superuser flows (portal "Accept & Sign") are not limited
        self.user.sale_approval_limit = 0.0
        order.with_user(self.user).sudo()._jin_check_approval_limit()

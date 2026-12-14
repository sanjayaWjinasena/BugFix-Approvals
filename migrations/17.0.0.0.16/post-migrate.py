"""BugFix-Approvals 17.0.0.0.16: approval limits per user (bug sheet row 37).

New users get 0 = no approval. Existing internal users keep today's behaviour:
Sales / Repair / Project unlimited (there was no approval by amount); PO by the
old groups ("> 500,000" -> unlimited, "<= 500,000" -> 500,000, others 0). The
mapping is logged; the administrator lowers the limits afterwards.
"""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["res.users"]._jin_init_approval_limits()

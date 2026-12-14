"""BugFix-Approvals 17.0.0.0.15: remove two test groups.

"TEST - SALES - 2" and "Test_MO_MarkAsDone" give no access right, record rule, menu or
view, and no code checks them: being in them changes nothing. Removed from the XML;
deleted here so existing databases lose them too.
"""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

MODULE = "BugFix-Approvals"
GROUPS = ["group_204_test_sales_2", "group_105_test_mo_markasdone"]


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for xmlid in GROUPS:
        group = env.ref(f"{MODULE}.{xmlid}", raise_if_not_found=False)
        if not group or group._name != "res.groups":
            continue
        name = group.full_name
        group.model_access.unlink()
        group.unlink()
        _logger.info("Removed test group %s (%s)", name, xmlid)

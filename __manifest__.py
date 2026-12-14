{
    "name": "Jinasena : Module : Approvals",
    "version": "17.0.0.0.16",
    "summary": "Studio-ported approval rules (75) + supporting security groups (15)",
    "author": "Jinasena Agricultural Machinery (Pvt) Ltd.",
    "category": "Extra Tools",
    "license": "LGPL-3",
    # approval_rules.xml references these upstream models via search-domain
    # on model_id (maintenance.request, mrp.production, purchase.order, sale.order)
    # + studio.approval.rule from web_studio. Cascade-upgrade traversal loads
    # modules strictly in topological order so these must be dep-declared
    # or the model isn't yet in registry.models when this data file runs.
    # Do NOT depend on studio_customization — Odoo SH does not ship a manifest for it.
    "depends": [
        "base_setup",
        "base_automation",
        "web_studio",
        "maintenance",
        "mrp",
        "purchase",
        "sale",
    ],
    "data": [
        "security/bugfix_approvals_security.xml",
        "data/maintenance_request_data.xml",
        "data/mrp_production_data.xml",
        "data/purchase_order_data.xml",
        "data/sale_order_data.xml",
        "views/res_users_views.xml",
        "views/purchase_order_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "application": True,
}

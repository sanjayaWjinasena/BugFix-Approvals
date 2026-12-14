def post_init_hook(env):
    """Fresh install on a database with users: same starting limits as the
    17.0.0.0.16 migration, so nobody loses the right to confirm Sales."""
    env["res.users"]._jin_init_approval_limits()

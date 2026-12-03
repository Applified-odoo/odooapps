from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCacheMethods(TransactionCase):

    def setUp(self):
        super().setUp()
        self.role_model = self.env['access.rights.management']
        self.test_user = self.env['res.users'].create({
            'name': 'DAC Test User',
            'login': 'dac_test_user',
            'group_ids': [Command.link(self.env.ref('base.group_user').id)],
        })
        self.company_id = self.env.company.id

    def test_menu_rules_empty_for_user_with_no_role(self):
        """User with no role returns empty frozensets and deny_all=False in overlay mode."""
        hidden, visible, deny_all = self.role_model._get_menu_rules_for_user(
            self.test_user.id, self.company_id,
        )
        self.assertIsInstance(hidden, frozenset)
        self.assertIsInstance(visible, frozenset)
        self.assertFalse(hidden)
        self.assertFalse(visible)
        self.assertFalse(deny_all)

    def test_view_rules_empty_for_user_with_no_role(self):
        """User with no role returns three empty tuples — no DB side-effect on caller."""
        field_rules, btn_names, page_rules = self.role_model._get_view_rules_for_user(
            self.test_user.id, self.company_id, 'sale.order',
        )
        self.assertIsInstance(field_rules, tuple)
        self.assertIsInstance(btn_names, tuple)
        self.assertIsInstance(page_rules, tuple)
        self.assertFalse(field_rules)
        self.assertFalse(btn_names)
        self.assertFalse(page_rules)

    def test_excluded_user_ids_cache_invalidated_on_clear(self):
        """_get_excluded_user_ids re-reads from DB after registry.clear_cache()."""
        param = self.env['ir.config_parameter'].sudo()
        arm = self.env['access.rights.management']
        param.set_param('app_access_control.excluded_user_ids', str(self.test_user.id))
        self.env.registry.clear_cache()
        self.assertIn(self.test_user.id, arm._get_excluded_user_ids())
        param.set_param('app_access_control.excluded_user_ids', '')
        self.env.registry.clear_cache()
        self.assertNotIn(self.test_user.id, arm._get_excluded_user_ids())

    def test_cache_invalidated_after_role_write(self):
        """registry.clear_cache() on role write removes stale cached result."""
        role = self.role_model.create({
            'name': 'DAC Cache Test Role',
            'user_ids': [Command.link(self.test_user.id)],
        })
        # Prime cache
        self.role_model._get_menu_rules_for_user(self.test_user.id, self.company_id)
        # Mutate role — write() calls registry.clear_cache(), so next call re-queries
        role.write({'active': False})
        hidden, visible, _deny_all = self.role_model._get_menu_rules_for_user(
            self.test_user.id, self.company_id,
        )
        # Inactive role must not appear — both frozensets empty
        self.assertFalse(hidden)
        self.assertFalse(visible)


@tagged('post_install', '-at_install')
class TestGroupAssignment(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.role_model = cls.env['access.rights.management']
        cls.test_group = cls.env['res.groups'].create({'name': 'AAC Test Group'})
        cls.test_user = cls.env['res.users'].create({
            'name': 'AAC Group Test User',
            'login': 'aac_group_test_user',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })

    def test_group_granted_on_role_create(self):
        """Creating a role with add_groups_ids immediately grants the group to users."""
        role = self.role_model.create({
            'name': 'AAC Grant On Create',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        self.assertIn(self.test_group, self.test_user.group_ids)
        role.unlink()

    def test_group_granted_when_user_added(self):
        """Adding a user to an existing role grants the role's groups to that user."""
        role = self.role_model.create({
            'name': 'AAC Grant On User Add',
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        self.assertNotIn(self.test_group, self.test_user.group_ids)
        role.write({'user_ids': [Command.link(self.test_user.id)]})
        self.assertIn(self.test_group, self.test_user.group_ids)
        role.unlink()

    def test_group_revoked_on_user_removal(self):
        """Removing a user from a role revokes groups that were granted by that role."""
        role = self.role_model.create({
            'name': 'AAC Revoke On User Remove',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        self.assertIn(self.test_group, self.test_user.group_ids)
        role.write({'user_ids': [Command.unlink(self.test_user.id)]})
        self.assertNotIn(self.test_group, self.test_user.group_ids)
        role.unlink()

    def test_group_revoked_on_role_deactivation(self):
        """Deactivating a role revokes its group grants from all users."""
        role = self.role_model.create({
            'name': 'AAC Revoke On Deactivate',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        self.assertIn(self.test_group, self.test_user.group_ids)
        role.write({'active': False})
        self.assertNotIn(self.test_group, self.test_user.group_ids)
        role.write({'active': True})

    def test_group_revoked_on_role_unlink(self):
        """Deleting a role revokes its group grants from all users."""
        role = self.role_model.create({
            'name': 'AAC Revoke On Delete',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        self.assertIn(self.test_group, self.test_user.group_ids)
        role.unlink()
        self.assertNotIn(self.test_group, self.test_user.group_ids)

    def test_group_revoked_when_removed_from_add_groups(self):
        """Removing a group from add_groups_ids revokes it from current users."""
        role = self.role_model.create({
            'name': 'AAC Revoke Dropped Group',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        self.assertIn(self.test_group, self.test_user.group_ids)
        role.write({'add_groups_ids': [Command.unlink(self.test_group.id)]})
        self.assertNotIn(self.test_group, self.test_user.group_ids)
        role.unlink()

    def test_multi_role_group_not_revoked_if_other_role_grants_it(self):
        """Group is preserved if another active role still grants it to the user."""
        role1 = self.role_model.create({
            'name': 'AAC Multi Role 1',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        role2 = self.role_model.create({
            'name': 'AAC Multi Role 2',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        # Remove user from role1 — role2 still grants the group
        role1.write({'user_ids': [Command.unlink(self.test_user.id)]})
        self.assertIn(self.test_group, self.test_user.group_ids)
        role1.unlink()
        role2.unlink()

    def test_overlap_constraint_raises_validation_error(self):
        """A group in both add_groups_ids and remove_groups_ids raises ValidationError."""
        with self.assertRaises(ValidationError):
            self.role_model.create({
                'name': 'AAC Overlap Role',
                'add_groups_ids': [Command.link(self.test_group.id)],
                'remove_groups_ids': [Command.link(self.test_group.id)],
            })

    def test_simultaneous_user_removal_and_group_clear(self):
        """Removing users and clearing add_groups_ids in one write correctly revokes groups."""
        role = self.role_model.create({
            'name': 'AAC Simultaneous Remove',
            'user_ids': [Command.link(self.test_user.id)],
            'add_groups_ids': [Command.link(self.test_group.id)],
        })
        self.assertIn(self.test_group, self.test_user.group_ids)
        # Simultaneous: clear users AND clear add_groups_ids in one write
        role.write({
            'user_ids': [Command.unlink(self.test_user.id)],
            'add_groups_ids': [Command.unlink(self.test_group.id)],
        })
        self.assertNotIn(self.test_group, self.test_user.group_ids)
        role.unlink()


@tagged('post_install', '-at_install')
class TestMenuVisibility(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.role_model = cls.env['access.rights.management']
        cls.test_user = cls.env['res.users'].create({
            'name': 'AAC Menu Test User',
            'login': 'aac_menu_test_user',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })
        cls.company_id = cls.env.company.id
        cls.menu_item_model = cls.env['menu.item']
        cls.settings_menu = cls.env.ref('base.menu_administration', raise_if_not_found=False)

    def _get_menu_proxy(self):
        if not self.settings_menu:
            self.skipTest("base.menu_administration not found")
        proxy = self.menu_item_model.search([('menu_id', '=', self.settings_menu.id)], limit=1)
        if not proxy:
            self.skipTest("No menu.item proxy for base.menu_administration — run post_init_hook")
        return proxy

    def test_hide_menu_rule(self):
        """A role with hide_menu_ids removes those menus for its users."""
        proxy = self._get_menu_proxy()
        role = self.role_model.create({
            'name': 'AAC Hide Menu Role',
            'user_ids': [Command.link(self.test_user.id)],
            'hide_menu_ids': [Command.link(proxy.id)],
        })
        hidden, visible, _ = self.role_model._get_menu_rules_for_user(self.test_user.id, self.company_id)
        self.assertIn(self.settings_menu.id, hidden)
        self.assertFalse(visible)
        role.unlink()

    def test_visible_menu_rule_produces_whitelist(self):
        """A role with visible_menu_ids produces a non-empty visible set and empty hidden set."""
        proxy = self._get_menu_proxy()
        role = self.role_model.create({
            'name': 'AAC Visible Menu Role',
            'user_ids': [Command.link(self.test_user.id)],
            'visible_menu_ids': [Command.link(proxy.id)],
        })
        hidden, visible, _ = self.role_model._get_menu_rules_for_user(self.test_user.id, self.company_id)
        self.assertFalse(hidden)
        self.assertIn(self.settings_menu.id, visible)
        role.unlink()

    def test_menu_rules_cleared_after_role_unlink(self):
        """Deleting a role clears cache — deleted role no longer produces menu rules."""
        proxy = self._get_menu_proxy()
        role = self.role_model.create({
            'name': 'AAC Menu Unlink Role',
            'user_ids': [Command.link(self.test_user.id)],
            'hide_menu_ids': [Command.link(proxy.id)],
        })
        hidden, _, __ = self.role_model._get_menu_rules_for_user(self.test_user.id, self.company_id)
        self.assertIn(self.settings_menu.id, hidden)
        role.unlink()
        hidden, visible, deny_all = self.role_model._get_menu_rules_for_user(self.test_user.id, self.company_id)
        self.assertFalse(hidden)
        self.assertFalse(visible)
        self.assertFalse(deny_all)


@tagged('post_install', '-at_install')
class TestAccessRightsGate(TransactionCase):

    def test_non_admin_cannot_read_roles(self):
        """Internal user without group_access_control_admin cannot read access.rights.management."""
        user = self.env['res.users'].create({
            'name': 'AAC Non-Admin',
            'login': 'aac_non_admin_gate',
            'group_ids': [Command.link(self.env.ref('base.group_user').id)],
        })
        with self.assertRaises(AccessError):
            self.env['access.rights.management'].with_user(user).search([])

    def test_non_admin_cannot_write_roles(self):
        """Internal user without group_access_control_admin cannot write access.rights.management."""
        user = self.env['res.users'].create({
            'name': 'AAC Non-Admin Write',
            'login': 'aac_non_admin_write',
            'group_ids': [Command.link(self.env.ref('base.group_user').id)],
        })
        role = self.env['access.rights.management'].create({'name': 'AAC Gate Test Role'})
        with self.assertRaises(AccessError):
            role.with_user(user).write({'name': 'Hacked'})

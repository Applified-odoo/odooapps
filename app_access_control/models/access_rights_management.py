import ipaddress
from datetime import datetime

import pytz
import werkzeug.exceptions

from odoo import _, api, fields, http, models, tools
from odoo.exceptions import ValidationError
from odoo.fields import Command


class SessionRestrictionError(werkzeug.exceptions.Forbidden):
    """Raised by IP or time-window access restrictions. Carries a reason code."""
    def __init__(self, reason, description=''):
        super().__init__(description=description)
        self.restriction_reason = reason  # 'ip' or 'time'


PROTECTED_GROUP_XMLIDS = [
    'base.group_user',
    'base.group_portal',
    'base.group_public',
    'base.group_system',
    'base.group_erp_manager',
]


class AccessRightsManagement(models.Model):
    _name = "access.rights.management"
    _description = "Access Rights Management"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _rec_names_search = ["name"]

    name = fields.Char("Role Name", required=True, tracking=True)
    active = fields.Boolean("Active", default=True, tracking=True)

    user_ids = fields.Many2many(
        "res.users",
        "access_management_users_rel",
        "access_rights_management_id",
        "user_id",
        string="Users",
        tracking=True,
    )

    company_ids = fields.Many2many(
        "res.company",
        "access_management_company_rel",
        "access_rights_management_id",
        "company_id",
        string="Companies",
        help="Leave empty to apply to all companies.",
    )

    add_groups_ids = fields.Many2many(
        "res.groups",
        "access_management_add_groups_rel",
        "access_rights_management_id",
        "group_id",
        string="Add Groups",
        help="These Odoo groups are granted to all users in this role.",
    )

    remove_groups_ids = fields.Many2many(
        "res.groups",
        "access_management_remove_groups_rel",
        "access_rights_management_id",
        "group_id",
        string="Remove Groups",
        help="These Odoo groups are revoked from all users in this role.",
    )

    hide_menu_ids = fields.Many2many(
        "menu.item",
        "access_management_hide_menu_rel",
        "access_rights_management_id",
        "menu_id",
        string="Hide Menus",
    )

    visible_menu_ids = fields.Many2many(
        "menu.item",
        "access_management_visible_menu_rel",
        "access_rights_management_id",
        "menu_id",
        string="Visible Menus",
        help="If any menus are listed here, users see ONLY these (plus their parent menus). Overrides Hidden Menus.",
    )

    hide_field_ids = fields.One2many(
        "hide.field",
        "access_rights_management_id",
        string="Hide Fields",
        copy=True,
    )

    hide_view_nodes_ids = fields.One2many(
        "hide.view.nodes",
        "access_rights_management_id",
        string="Buttons / Tabs",
        copy=True,
    )

    # Per-model CRUD restrictions
    model_permission_ids = fields.One2many(
        'role.model.permission',
        'role_id',
        string='Model Permissions',
        copy=True,
    )

    accessible_model_ids = fields.Many2many(
        'ir.model',
        compute='_compute_accessible_model_ids',
        store=False,
        string='Accessible Models',
        help='Models accessible via this role\'s Add Groups — used to filter the Model Permissions picker.',
    )

    @api.depends('add_groups_ids')
    def _compute_accessible_model_ids(self):
        for rec in self:
            if not rec.add_groups_ids:
                rec.accessible_model_ids = self.env['ir.model']
            else:
                accesses = self.env['ir.model.access'].sudo().search([
                    ('group_id', 'in', rec.add_groups_ids.ids),
                    ('active', '=', True),
                ])
                rec.accessible_model_ids = accesses.mapped('model_id')

    # Time-based access window
    time_restriction = fields.Boolean('Enable Time Restriction', default=False)
    allowed_weekday_ids = fields.Many2many(
        'role.weekday',
        'role_weekday_rel',
        'role_id',
        'weekday_id',
        string='Allowed Days',
    )
    time_from = fields.Float('From', default=0.0, help='Start of allowed window (24h, e.g. 8.5 = 08:30)')
    time_to = fields.Float('To', default=23.99, help='End of allowed window (24h, e.g. 20.0 = 20:00)')

    # IP restriction
    ip_restriction = fields.Boolean('Enable IP Restriction', default=False)
    allowed_ip_ids = fields.One2many(
        'role.allowed.ip',
        'role_id',
        string='Allowed IPs / Networks',
        copy=True,
    )

    @api.constrains('ip_restriction', 'allowed_ip_ids')
    def _check_ip_restriction_has_ips(self):
        for rec in self:
            if rec.ip_restriction and not rec.allowed_ip_ids:
                raise ValidationError(
                    _("Role '%s': IP Restriction is enabled but no IP addresses are configured. "
                      "Add at least one allowed IP/CIDR or disable IP Restriction.")
                    % rec.name,
                )

    @api.constrains('add_groups_ids', 'remove_groups_ids')
    def _check_no_group_overlap(self):
        for rec in self:
            overlap = rec.add_groups_ids & rec.remove_groups_ids
            if overlap:
                raise ValidationError(
                    _("The same group cannot be in both 'Add Groups' and 'Remove Groups': %s")
                    % ', '.join(overlap.mapped('full_name')),
                )

    def _get_protected_group_ids(self):
        ids = set()
        for xmlid in PROTECTED_GROUP_XMLIDS:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if group:
                ids.add(group.id)
        return ids

    def _get_strict_mode(self):
        return self.env['ir.config_parameter'].sudo().get_param(
            'app_access_control.mode', 'overlay',
        ) == 'strict'

    def _reapply_strict_groups_for_users(self, users, exclude_ids=None):
        """Strict mode: recalculate group assignments for given users from all their active roles."""
        protected = self._get_protected_group_ids()
        base_domain = [('active', '=', True)]
        if exclude_ids:
            base_domain.append(('id', 'not in', list(exclude_ids)))
        for user in users:
            all_roles = self.sudo().search(base_domain + [('user_ids', 'in', user.id)])
            total_granted = set(all_roles.mapped('add_groups_ids').ids)
            current = set(user.group_ids.ids) - protected
            to_revoke = current - total_granted
            to_grant = total_granted - set(user.group_ids.ids)
            commands = (
                [Command.unlink(gid) for gid in to_revoke] +
                [Command.link(gid) for gid in to_grant]
            )
            if commands:
                user.sudo().write({'group_ids': commands})

    def _apply_group_changes(self):
        """Apply this role's group grants to its current users."""
        protected = self._get_protected_group_ids()
        strict = self._get_strict_mode()
        if strict:
            affected_users = self.filtered('active').mapped('user_ids')
            if affected_users:
                self._reapply_strict_groups_for_users(affected_users)
            return
        for rec in self:
            if not rec.active or not rec.user_ids or (not rec.add_groups_ids and not rec.remove_groups_ids):
                continue
            remove_safe = set(rec.remove_groups_ids.ids) - protected
            commands = (
                [Command.link(gid) for gid in rec.add_groups_ids.ids] +
                [Command.unlink(gid) for gid in remove_safe]
            )
            if commands:
                for user in rec.user_ids:
                    user.sudo().write({'group_ids': commands})

    def _revoke_groups_from_users(self, users, add_groups=None, remove_groups=None):
        """Revoke this role's group grants from users no longer in the role.
        Uses add_groups/remove_groups (pre-write state) when given so simultaneous
        user-removal + group-list-clear does not silently skip revocation.
        Skips any group that another active role of the same user still grants.
        """
        protected = self._get_protected_group_ids()
        for rec in self:
            effective_add = add_groups if add_groups is not None else rec.add_groups_ids
            effective_remove = remove_groups if remove_groups is not None else rec.remove_groups_ids
            if not effective_add and not effective_remove:
                continue
            for user in users:
                other_roles = self.sudo().search([
                    ('user_ids', 'in', user.id),
                    ('active', '=', True),
                    ('id', 'not in', rec.ids),
                ])
                other_add = set(other_roles.mapped('add_groups_ids').ids)
                other_remove = set(other_roles.mapped('remove_groups_ids').ids) - protected
                revoke = set(effective_add.ids) - protected - other_add
                restore = set(effective_remove.ids) - other_remove
                commands = (
                    [Command.unlink(gid) for gid in revoke] +
                    [Command.link(gid) for gid in restore]
                )
                if commands:
                    user.sudo().write({'group_ids': commands})

    def _revoke_specific_groups_from_users(self, groups, users):
        """Revoke given groups from given users, skipping any another active role still grants."""
        protected = self._get_protected_group_ids()
        revoke_ids = set(groups.ids) - protected
        if not revoke_ids or not users:
            return
        for user in users:
            other_roles = self.sudo().search([
                ('user_ids', 'in', user.id),
                ('active', '=', True),
                ('id', 'not in', self.ids),
            ])
            other_add = set(other_roles.mapped('add_groups_ids').ids)
            safe_to_revoke = revoke_ids - other_add
            if safe_to_revoke:
                user.sudo().write({
                    'group_ids': [Command.unlink(gid) for gid in safe_to_revoke],
                })

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._apply_group_changes()
        self.env.registry.clear_cache()
        return records

    def write(self, vals):
        track_groups = any(k in vals for k in ('user_ids', 'add_groups_ids', 'remove_groups_ids'))
        track_active = 'active' in vals
        capture = track_groups or track_active
        users_before = {rec.id: rec.user_ids for rec in self} if capture else {}
        active_before = {rec.id: rec.active for rec in self} if track_active else {}
        # Capture pre-write groups whenever any group-related field changes so that
        # simultaneous user-removal + group-list-clear passes the correct groups to revoke.
        add_groups_before = {rec.id: rec.add_groups_ids for rec in self} if track_groups else {}
        remove_groups_before = {rec.id: rec.remove_groups_ids for rec in self} if track_groups else {}
        result = super().write(vals)
        strict = self._get_strict_mode()
        if track_groups:
            for rec in self:
                removed = users_before.get(rec.id, self.env['res.users']) - rec.user_ids
                if removed:
                    if strict:
                        # User is already removed from role after super().write(); search won't include this role
                        rec._reapply_strict_groups_for_users(removed)
                    else:
                        rec._revoke_groups_from_users(
                            removed,
                            add_groups=add_groups_before.get(rec.id),
                            remove_groups=remove_groups_before.get(rec.id),
                        )
        if track_active:
            for rec in self:
                if active_before.get(rec.id, True) and not rec.active:
                    users = users_before.get(rec.id, self.env['res.users'])
                    if users:
                        if strict:
                            # Role is now inactive; active=True search skips it automatically
                            rec._reapply_strict_groups_for_users(users)
                        elif rec.add_groups_ids or rec.remove_groups_ids:
                            rec._revoke_groups_from_users(users)
        if 'add_groups_ids' in vals and not strict:
            for rec in self:
                dropped = add_groups_before.get(rec.id, self.env['res.groups']) - rec.add_groups_ids
                if dropped and rec.user_ids:
                    rec._revoke_specific_groups_from_users(dropped, rec.user_ids)
        self._apply_group_changes()
        self.env.registry.clear_cache()
        return result

    def unlink(self):
        strict = self._get_strict_mode()
        for rec in self:
            if not rec.user_ids:
                continue
            if strict:
                # Exclude this role's id so its grants are not counted for the removed users
                rec._reapply_strict_groups_for_users(rec.user_ids, exclude_ids=[rec.id])
            elif rec.add_groups_ids or rec.remove_groups_ids:
                rec._revoke_groups_from_users(rec.user_ids)
        result = super().unlink()
        self.env.registry.clear_cache()
        return result

    @api.model
    @tools.ormcache()
    def _get_excluded_user_ids(self):
        """Return frozenset of user IDs that bypass all access control restrictions."""
        param = self.env['ir.config_parameter'].sudo().get_param(
            'app_access_control.excluded_user_ids', '',
        )
        return frozenset(int(x) for x in param.split(',') if x.strip().isdigit())

    @api.model
    @tools.ormcache('uid', 'company_id', 'model_name')
    def _get_model_crud_restrictions(self, uid, company_id, model_name):
        """Return frozenset of blocked operation strings for this user+model.
        Empty set = no restriction beyond standard ir.model.access.
        """
        roles = self.sudo().search([
            ('user_ids', 'in', uid),
            ('active', '=', True),
        ]).filtered(lambda r: not r.company_ids or company_id in r.company_ids.ids)
        blocked = set()
        for role in roles:
            for perm in role.model_permission_ids.filtered(
                lambda p: p.model_id.model == model_name,
            ):
                if not perm.perm_read:
                    blocked.add('read')
                if not perm.perm_write:
                    blocked.add('write')
                if not perm.perm_create:
                    blocked.add('create')
                if not perm.perm_unlink:
                    blocked.add('unlink')
        return frozenset(blocked)

    @api.model
    @tools.ormcache('uid')
    def _get_session_restriction_flags(self, uid):
        """Return (has_time, has_ip) booleans — cached so the HTTP check is near-free."""
        roles = self.sudo().search([('user_ids', 'in', uid), ('active', '=', True)])
        return (
            any(r.time_restriction for r in roles),
            any(r.ip_restriction for r in roles),
        )

    @api.model
    def _check_session_restrictions(self):
        """Check time-window and IP restrictions for the current HTTP session user.
        Called from ir.http._auth_method_user — only runs when request is active.
        """
        if not http.request or self.env.su:
            return
        uid = self.env.uid
        if not uid:
            return
        # Portal and public users access the website frontend — never apply backend restrictions
        if self.env.user.share:
            return
        # Access control admins are never blocked by time/IP
        admin_group = self.env.ref('app_access_control.group_access_control_admin', raise_if_not_found=False)
        if admin_group and uid in admin_group.user_ids.ids:
            return
        has_time, has_ip = self._get_session_restriction_flags(uid)
        if not has_time and not has_ip:
            return
        # Only load roles when at least one restriction type is active
        roles = self.sudo().search([('user_ids', 'in', uid), ('active', '=', True)])
        if has_time:
            self._check_time_window(roles)
        if has_ip:
            self._check_ip_allowlist(roles)

    def _check_time_window(self, roles):
        """Raise Forbidden if the current time is outside any enabled time-window role."""
        restricted = roles.filtered('time_restriction')
        if not restricted:
            return
        user_tz = self.env.user.tz or 'UTC'
        try:
            tz = pytz.timezone(user_tz)
        except pytz.UnknownTimeZoneError:
            tz = pytz.UTC
        now_local = datetime.now(pytz.UTC).astimezone(tz)
        weekday = now_local.weekday()  # 0=Mon, 6=Sun
        hour = now_local.hour + now_local.minute / 60.0
        for role in restricted:
            allowed_days = set(role.allowed_weekday_ids.mapped('weekday_number'))
            if allowed_days and weekday not in allowed_days:
                msg = 'time'
                raise SessionRestrictionError(msg, _("Access Denied: Your account is not permitted to access the system on this day."))
            tf, tt = role.time_from, role.time_to
            if tf <= tt:
                in_window = tf <= hour < tt
            else:
                # Overnight window (e.g. 22:00 - 06:00)
                in_window = hour >= tf or hour < tt
            if not in_window:
                msg = 'time'
                raise SessionRestrictionError(msg, _("Access Denied: Your account is not permitted to access the system at this time."))

    def _check_ip_allowlist(self, roles):
        """Raise Forbidden if the request IP is not in any enabled IP-allowlist role."""
        restricted = roles.filtered('ip_restriction')
        if not restricted:
            return
        # shortcut: uses REMOTE_ADDR only; upgrade if behind a trusted reverse proxy to use X-Forwarded-For
        client_ip = http.request.httprequest.environ.get('REMOTE_ADDR', '')
        if not client_ip:
            return
        try:
            client = ipaddress.ip_address(client_ip)
        except ValueError:
            msg = 'ip'
            raise SessionRestrictionError(msg, _("Access Denied: Unable to verify your network address."))
        for role in restricted:
            if not role.allowed_ip_ids:
                # IP restriction enabled but no IPs configured → block all
                msg = 'ip'
                raise SessionRestrictionError(msg, _("Access Denied: Your connection is not permitted from this network."))
            allowed = False
            for ip_rec in role.allowed_ip_ids:
                try:
                    if client in ipaddress.ip_network(ip_rec.ip_cidr, strict=False):
                        allowed = True
                        break
                except ValueError:
                    continue
            if not allowed:
                msg = 'ip'
                raise SessionRestrictionError(msg, _("Access Denied: Your connection is not permitted from this network."))

    @api.model
    @tools.ormcache('uid', 'company_id', 'mode')
    def _get_menu_rules_for_user(self, uid, company_id, mode='overlay'):
        """Return (frozenset hidden_ids, frozenset visible_ids_with_ancestors, bool deny_all).
        deny_all=True means strict mode and user has no active role — show nothing.
        Cached per (uid, company_id, mode); cleared on role save via registry.clear_cache().
        """
        roles = self.sudo().search([
            ('user_ids', 'in', uid),
            ('active', '=', True),
        ]).filtered(lambda r: not r.company_ids or company_id in r.company_ids.ids)
        if not roles:
            return frozenset(), frozenset(), mode == 'strict'
        visible_base = roles.mapped('visible_menu_ids.menu_id')
        if visible_base:
            visible_ids = set(visible_base.ids)
            for menu in visible_base:
                parent = menu.parent_id
                while parent:
                    visible_ids.add(parent.id)
                    parent = parent.parent_id
            return frozenset(), frozenset(visible_ids), False
        if mode == 'strict':
            return frozenset(), frozenset(), True
        return frozenset(roles.mapped('hide_menu_ids.menu_id').ids), frozenset(), False

    @api.model
    @tools.ormcache('uid', 'company_id', 'model_name')
    def _get_view_rules_for_user(self, uid, company_id, model_name):
        """Return (field_rules tuple, btn_names tuple, page_rules tuple) — hashable.
        Cached per (uid, company_id, model_name); cleared on role save via registry.clear_cache().
        """
        base_domain = [
            '|',
            ('access_rights_management_id.company_ids', '=', False),
            ('access_rights_management_id.company_ids', 'in', company_id),
            ('access_rights_management_id.active', '=', True),
            ('access_rights_management_id.user_ids', 'in', uid),
        ]
        model_domain = base_domain + [('model_id.model', '=', model_name)]
        field_rules = tuple(
            (tuple(rule.field_id.mapped('name')), rule.invisible, rule.readonly, rule.required, rule.external_link)
            for rule in self.env['hide.field'].sudo().search(model_domain)
        )
        btn_names = []
        page_rules = []
        for rule in self.env['hide.view.nodes'].sudo().search(model_domain):
            btn_names.extend(btn.attribute_name for btn in rule.btn_store_model_nodes_ids if btn.attribute_name)
            for page in rule.page_store_model_nodes_ids:
                if page.attribute_name:
                    page_rules.append(('name', page.attribute_name))
                elif page.attribute_string:
                    page_rules.append(('string', page.attribute_string))
        return field_rules, tuple(btn_names), tuple(page_rules)

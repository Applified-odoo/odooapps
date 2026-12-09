{
    "name": "Direct Print (Browser Popup)",
    "version": "19.0.1.0.0",
    "summary": "Open the browser printer dialog or PDF preview tab directly when printing PDF reports — zero external software",
    "category": "Extra Tools",
    "author": "Applified Technology Solutions Pvt. Ltd.",
    "website": "https://applified.in",
    "support": "odoo@applified.in",
    "license": "LGPL-3",
    "depends": ["web", "base", "base_setup"],
    "data": [
        "security/direct_print_security.xml",
        "views/res_config_settings_views.xml",
        "views/res_users_views.xml",
        "views/ir_actions_report_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "app_direct_print/static/src/scss/direct_print.scss",
            "app_direct_print/static/src/xml/direct_print_dialog.xml",
            "app_direct_print/static/src/js/direct_print_handler.js",
        ],
    },
    "images": [
        "static/description/banner.png",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}

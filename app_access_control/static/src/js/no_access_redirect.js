/** @odoo-module **/

// XHR intercept: when the server redirects any JSON-RPC request to our
// no-access page (IP or time restriction), navigate the whole page there.
// Odoo 19 uses XMLHttpRequest for all JSON-RPC calls. We add our "load"
// listener inside open() so it fires BEFORE Odoo's own listener.
// stopImmediatePropagation() prevents Odoo's listener from running, which
// stops it from hitting JSON.parse(html) → SyntaxError → blank page.
(function () {
    const NO_ACCESS_PATH = "/app-access-control/no-access";
    let navigatingToNoAccess = false;

    const _origOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
        this.addEventListener("load", function (event) {
            if (this.responseURL && this.responseURL.includes(NO_ACCESS_PATH)) {
                // Block Odoo's load handler so JSON.parse(html) never runs
                event.stopImmediatePropagation();
                if (!navigatingToNoAccess) {
                    navigatingToNoAccess = true;
                    window.location.assign(this.responseURL);
                }
            }
        });
        return _origOpen.apply(this, arguments);
    };
})();

import { Component, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { user } from "@web/core/user";
import { rpc } from "@web/core/network/rpc";

class NoAccessPage extends Component {
    static props = ["*"];
    static template = xml`
        <div style="display:flex;align-items:center;justify-content:center;height:100%;
                    background:#f0eff5;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
            <div style="background:#fff;border-radius:16px;box-shadow:0 8px 32px rgba(0,0,0,0.10);
                        padding:56px 48px 48px;max-width:480px;width:calc(100% - 32px);text-align:center;">
                <div style="width:88px;height:88px;background:#fff3e0;border-radius:50%;
                            display:flex;align-items:center;justify-content:center;margin:0 auto 32px;">
                    <svg viewBox="0 0 24 24" style="width:44px;height:44px;fill:#e67e22;">
                        <path d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1
                                 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9
                                 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2
                                 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71
                                 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2z"/>
                    </svg>
                </div>
                <h1 style="font-size:1.6rem;font-weight:700;color:#1a1a1a;margin-bottom:14px;">
                    Access Restricted
                </h1>
                <p style="color:#666;font-size:0.95rem;line-height:1.65;margin-bottom:36px;">
                    Hello <strong t-esc="userName"/>,<br/>
                    your account has not been assigned any access role in this system.
                    Please contact your administrator to request the permissions needed to work here.
                </p>
                <a href="/web/session/logout"
                   style="display:inline-block;padding:12px 32px;background:#714b67;color:#fff;
                          text-decoration:none;border-radius:8px;font-size:0.95rem;font-weight:500;">
                    Sign Out
                </a>
                <p style="margin-top:28px;font-size:0.78rem;color:#aaa;line-height:1.5;">
                    If you believe this is a mistake, ask your administrator to assign you a role in
                    <strong>Settings &#8594; Access Rights Management</strong>.
                </p>
            </div>
        </div>
    `;

    setup() {
        this.userName = user.name;
    }
}

registry.category("actions").add("app_access_control.no_access_action", NoAccessPage);

const noAccessService = {
    dependencies: ["menu", "action"],
    start(env, { menu, action }) {
        env.bus.addEventListener(
            "WEB_CLIENT_READY",
            async () => {
                if (menu.getApps().length === 0) {
                    // Only block if this module is the reason for zero apps:
                    //   strict mode (unassigned users see nothing), OR
                    //   overlay mode but the user has an active role (role hid everything).
                    // In overlay mode with no role, zero apps is a standard Odoo permissions
                    // issue — this module isn't blocking them, so don't show our page.
                    let shouldBlock = true;
                    try {
                        const info = await rpc("/app-access-control/session-info", {});
                        if (info.mode === "overlay" && !info.has_role) {
                            shouldBlock = false;
                        }
                    } catch (_e) {
                        // If the RPC fails, fall back to showing the page (safe default).
                    }
                    if (shouldBlock) {
                        action.doAction({
                            type: "ir.actions.client",
                            tag: "app_access_control.no_access_action",
                            target: "main",
                        });
                    }
                } else if (window.location.pathname.includes("no_access_action")) {
                    // Access was granted since last visit; clear the stale no-access URL
                    window.location.replace("/odoo");
                }
            },
            { once: true },
        );
    },
};

registry.category("services").add("app_access_control.no_access_check", noAccessService);

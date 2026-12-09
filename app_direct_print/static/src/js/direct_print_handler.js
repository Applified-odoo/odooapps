import { Component } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { getReportUrl } from "@web/webclient/actions/reports/utils";

class AskPrintDialog extends Component {
    static template = "app_direct_print.AskPrintDialog";
    static components = { Dialog };
    static props = {
        reportTitle: { type: String },
        onSelect: { type: Function },
        close: { type: Function },
    };
}

function isSafariBrowser() {
    const ua = navigator.userAgent || "";
    return /safari/i.test(ua) && !/chrome|crios|android|edg/i.test(ua);
}

function askUserPrintChoice(env, reportTitle) {
    return new Promise((resolve) => {
        let resolved = false;
        const finish = (choice, closeFn) => {
            if (!resolved) {
                resolved = true;
                resolve(choice);
            }
            if (closeFn) {
                closeFn();
            }
        };
        const closeDialog = env.services.dialog.add(
            AskPrintDialog,
            {
                reportTitle,
                onSelect: (choice) => finish(choice, closeDialog),
            },
            {
                onClose: () => {
                    if (!resolved) {
                        resolved = true;
                        resolve("cancel");
                    }
                },
            }
        );
    });
}

async function fetchPdfBlobUrl(reportUrl) {
    const response = await fetch(reportUrl, { credentials: "same-origin" });
    if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
    }
    const contentType = response.headers.get("content-type") || "";
    if (!contentType.includes("pdf")) {
        return null;
    }
    const blob = await response.blob();
    return URL.createObjectURL(blob);
}

function openBlobInNewTab(blobUrl) {
    const win = window.open(blobUrl, "_blank");
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
    return Boolean(win);
}

function printBlobViaIframe(blobUrl) {
    return new Promise((resolve, reject) => {
        const iframe = document.createElement("iframe");
        iframe.style.position = "fixed";
        iframe.style.left = "-9999px";
        iframe.style.top = "0";
        iframe.style.width = "1px";
        iframe.style.height = "1px";
        iframe.style.border = "0";
        iframe.src = blobUrl;

        const cleanup = () => {
            setTimeout(() => {
                iframe.remove();
                URL.revokeObjectURL(blobUrl);
            }, 60000);
        };

        iframe.onload = () => {
            try {
                const win = iframe.contentWindow;
                win.focus();
                win.print();
                cleanup();
                resolve();
            } catch (err) {
                cleanup();
                reject(err);
            }
        };

        iframe.onerror = () => {
            cleanup();
            reject(new Error("Failed to load PDF for printing."));
        };

        document.body.appendChild(iframe);
    });
}

/**
 * Intercepts qweb-pdf report actions for popup, new-tab, or ask-every-time modes.
 */
async function directPrintReportHandler(action, options, env) {
    if (action.report_type !== "qweb-pdf") {
        return false;
    }

    let mode = await env.services.orm.call(
        "ir.actions.report",
        "get_direct_print_mode",
        [action.report_name]
    );

    if (mode === "ask") {
        mode = await askUserPrintChoice(
            env,
            action.display_name || action.name || _t("Document")
        );
        if (mode === "cancel") {
            return true;
        }
    }

    if (mode !== "popup" && mode !== "tab") {
        return false;
    }

    const downloadContext = { ...user.context, ...(action.context || {}) };
    const reportUrl = getReportUrl(action, "pdf", downloadContext);

    env.services.ui.block();
    try {
        const blobUrl = await fetchPdfBlobUrl(reportUrl);
        if (!blobUrl) {
            return false;
        }

        if (mode === "tab" || isSafariBrowser()) {
            const opened = openBlobInNewTab(blobUrl);
            if (!opened) {
                throw new Error("Popup blocked");
            }
            return true;
        }

        await printBlobViaIframe(blobUrl);
        return true;
    } catch (error) {
        env.services.notification.add(
            _t("Could not open the print view directly. Downloading PDF instead."),
            { type: "warning" }
        );
        return false;
    } finally {
        env.services.ui.unblock();
    }
}

registry
    .category("ir.actions.report handlers")
    .add("app_direct_print_handler", directPrintReportHandler, { sequence: 10 });

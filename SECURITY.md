# Security policy

BillingAgentsLocal is early-stage software intended for one trusted local OS user. There is no supported internet-facing deployment or multi-user authentication layer. The latest development branch receives fixes; older versions have no separate security maintenance commitment.

## Report a vulnerability

Please do not post exploit details or sensitive documents in a public issue.

If GitHub private vulnerability reporting is enabled, use **Security → Report a vulnerability** on the repository. Otherwise, contact the owner through an available contact method on [Ashir Shaikh's GitHub profile](https://github.com/AshirShaikh99) to arrange a private report. If no private channel is available, request one without publishing the vulnerability details. This document does not imply private reporting has already been enabled.

Include the affected revision, platform, impact, minimal reproduction using synthetic data, and any proposed mitigation. Remove credentials, private invoices, personal data and sensitive paths. Maintainers will assess reports as capacity allows; no response deadline or bounty is promised.

## Local operating assumptions

Keep the application and model server on loopback. Protect workspace folders using OS permissions and disk encryption as appropriate. Application storage is not automatically encrypted. Run only trusted model servers and locally trained matcher artifacts; Python pickle/joblib files can execute code when loaded. Download assets from sources you trust and observe their licenses.

Do not attach live workspace databases or original customer documents to reports. Prefer a new workspace containing a minimal synthetic example. Export approval is a review record, not authorization to send a message or make a payment.

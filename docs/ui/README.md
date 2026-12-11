# ATLAS Control UI gallery

Open **`index.html`** for the clickable gallery, or view the contact sheets directly:

- [Every desktop page](desktop-contact-sheet.png)
- [Every mobile page at 390 px](mobile-contact-sheet.png)
- [Loading, error, validation, summary, compute and chart states](states-contact-sheet.png)
- [Complete feature and implementation guide](FEATURES.md)

The `desktop/` and `mobile/` directories contain 13 full-resolution pages each. `desktop/states/` contains eight interaction captures, for **34 browser captures total** plus three contact sheets.

## Capture boundary

Captured on 9 December 2026 using headless Chrome, the production frontend, and a temporary local ATLAS API instance. Standard pages show nine offline nodes and real empty/unavailable states. No hardware deployment is represented.

[`desktop/states/node-charts-FIXTURE.png`](desktop/states/node-charts-FIXTURE.png) contains two temporary, explicitly labeled hardware-free reports used to demonstrate historical charts. [`desktop/states/work-plan-FIXTURE.png`](desktop/states/work-plan-FIXTURE.png) uses a browser-intercepted local plan response to demonstrate review and approval; it is not an NVIDIA response. API validation and real local worker execution are tested separately. The fixture database, agent/admin credentials, and local listener were removed afterward. No screenshots contain credentials.

The capture run reported no external requests, JavaScript page errors, unexpected console errors, or horizontal page overflow.

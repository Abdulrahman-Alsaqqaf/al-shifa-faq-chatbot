# Al-Shifa interface

Product UI for Arabic-speaking visitors to the Sana'a medical center and evaluators reviewing session logs. The primary task is asking an FAQ question; the dashboard supports inspecting the resulting request.

Preserve the existing navy (#0f2942), teal (#0e8a8a), white surfaces and pale blue background. Runtime tokens in web/styles.css are canonical. Use Tahoma/Segoe UI Arabic-capable system fonts without a network dependency. Main text is 16px with generous Arabic line height; numbers use tabular figures and isolated LTR runs.

Chat uses readable message columns, clearly named speakers, a multiline composer, pending feedback and recoverable errors. Dashboard uses compact figures, search/filter controls, 25 rows per page and full details in a dialog. Newest requests appear first. Export includes all loaded session records, independent of the current filter. Session records reset on server restart.

Both dialogs share focus trapping, Escape dismissal, background inertness and focus restoration. Controls have visible focus and at least 44px touch targets. Long text wraps in messages and details; table previews clamp and remain readable in details. No decorative animation of messages or metrics. Pointer press feedback lasts 120ms; reduced motion removes transforms.

This is an operational app, not a marketing landing page: preserve chat bubbles, tabs, real fixture phone data and natural dashboard height instead of importing marketing heroes, stock photos, scroll scenes or mandatory full-screen sections.

Preview route /dev/ui is opt-in via SHIFA_UI_PREVIEW=1. Demo fixtures never enter live request logs or contact Gemini.

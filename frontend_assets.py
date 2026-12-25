"""Explicit public application assets; never serve arbitrary filesystem paths."""

FRONTEND_STATIC = {
    '/frontend/app.js': ('frontend/app.js', 'application/javascript'),
    '/frontend/core/api.js': ('frontend/core/api.js', 'application/javascript'),
    '/frontend/core/catalog.js': ('frontend/core/catalog.js', 'application/javascript'),
    '/frontend/core/dom.js': ('frontend/core/dom.js', 'application/javascript'),
    '/frontend/core/finance.js': ('frontend/core/finance.js', 'application/javascript'),
    '/frontend/core/format.js': ('frontend/core/format.js', 'application/javascript'),
    '/frontend/core/navigation.js': ('frontend/core/navigation.js', 'application/javascript'),
    '/frontend/core/session.js': ('frontend/core/session.js', 'application/javascript'),
    '/frontend/events.js': ('frontend/events.js', 'application/javascript'),
    '/frontend/features/budgets.js': ('frontend/features/budgets.js', 'application/javascript'),
    '/frontend/features/dashboard.js': ('frontend/features/dashboard.js', 'application/javascript'),
    '/frontend/features/goals.js': ('frontend/features/goals.js', 'application/javascript'),
    '/frontend/features/n26-import.js': ('frontend/features/n26-import.js', 'application/javascript'),
    '/frontend/features/movements.js': ('frontend/features/movements.js', 'application/javascript'),
    '/frontend/features/net-worth.js': ('frontend/features/net-worth.js', 'application/javascript'),
    '/frontend/features/recurring.js': ('frontend/features/recurring.js', 'application/javascript'),
    '/frontend/features/settings-ui.js': ('frontend/features/settings-ui.js', 'application/javascript'),
    '/frontend/features/settings.js': ('frontend/features/settings.js', 'application/javascript'),
    '/frontend/features/spaces.js': ('frontend/features/spaces.js', 'application/javascript'),
    '/frontend/styles.css': ('frontend/styles.css', 'text/css; charset=utf-8'),
}

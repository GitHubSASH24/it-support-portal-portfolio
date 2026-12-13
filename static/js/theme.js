(() => {
    const key = 'it-support-portal.theme';
    const root = document.documentElement;
    const system = window.matchMedia('(prefers-color-scheme: dark)');
    let chosen = null;
    try {
        const stored = localStorage.getItem(key);
        if (stored === 'light' || stored === 'dark') chosen = stored;
    } catch (_) { /* The theme still works when browser storage is unavailable. */ }

    function apply(theme) {
        root.dataset.theme = theme;
        root.style.colorScheme = theme;
        document.querySelectorAll('[data-theme-select]').forEach((select) => {
            select.value = chosen || 'system';
        });
    }

    apply(chosen || (system.matches ? 'dark' : 'light'));
    document.addEventListener('DOMContentLoaded', () => {
        apply(root.dataset.theme);
        document.querySelectorAll('[data-theme-select]').forEach((select) => {
            select.addEventListener('change', () => {
                chosen = ['light', 'dark'].includes(select.value) ? select.value : null;
                try {
                    if (chosen) localStorage.setItem(key, chosen);
                    else localStorage.removeItem(key);
                } catch (_) { /* Optional persistence. */ }
                apply(chosen || (system.matches ? 'dark' : 'light'));
            });
        });
    });
    system.addEventListener('change', () => {
        if (!chosen) apply(system.matches ? 'dark' : 'light');
    });
    window.addEventListener('storage', (event) => {
        if (event.key !== key) return;
        chosen = ['light', 'dark'].includes(event.newValue) ? event.newValue : null;
        apply(chosen || (system.matches ? 'dark' : 'light'));
    });
})();

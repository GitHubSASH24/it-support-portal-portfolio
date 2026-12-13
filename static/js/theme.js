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
        document.querySelectorAll('[data-theme-toggle]').forEach((button) => {
            const next = theme === 'dark' ? 'light' : 'dark';
            button.textContent = next === 'dark' ? 'Dark mode' : 'Light mode';
            button.setAttribute('aria-label', `Switch to ${next} mode`);
            button.hidden = false;
        });
    }

    apply(chosen || (system.matches ? 'dark' : 'light'));
    document.addEventListener('DOMContentLoaded', () => {
        apply(root.dataset.theme);
        document.querySelectorAll('[data-theme-toggle]').forEach((button) => {
            button.addEventListener('click', () => {
                chosen = root.dataset.theme === 'dark' ? 'light' : 'dark';
                try { localStorage.setItem(key, chosen); } catch (_) { /* Optional persistence. */ }
                apply(chosen);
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

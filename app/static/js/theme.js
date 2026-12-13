(() => {
    const root = document.documentElement;
    const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');
    const storageKey = 'theme';
    let preference;

    function readPreference() {
        try {
            const theme = localStorage.getItem(storageKey);
            return theme === 'light' || theme === 'dark' ? theme : null;
        } catch {
            return null;
        }
    }

    function applyTheme() {
        const theme = preference || (systemTheme.matches ? 'dark' : 'light');
        if (theme !== root.dataset.theme) {
            root.dataset.theme = theme;
            window.dispatchEvent(new CustomEvent('themechange', { detail: { theme } }));
        }
        const label = theme === 'dark' ? 'Light Theme' : 'Dark Theme';
        document.querySelectorAll('.theme-label-text').forEach(node => {
            node.textContent = label;
        });
        document.querySelectorAll('[data-theme-toggle]').forEach(button => {
            button.setAttribute('aria-label', 'Switch to ' + label.toLowerCase());
        });
    }

    preference = readPreference();
    applyTheme();
    document.addEventListener('DOMContentLoaded', applyTheme);
    systemTheme.addEventListener('change', applyTheme);
    window.addEventListener('storage', event => {
        if (event.key !== storageKey && event.key !== null) return;
        preference = readPreference();
        applyTheme();
    });

    document.addEventListener('click', event => {
        if (!event.target.closest('[data-theme-toggle]')) return;
        preference = root.dataset.theme === 'dark' ? 'light' : 'dark';
        try {
            localStorage.setItem(storageKey, preference);
        } catch {
            // The current tab can still switch themes when storage is unavailable.
        }
        applyTheme();
    });
})();

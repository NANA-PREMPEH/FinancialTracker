// Rebuild from the repository root with npx tailwindcss@3.4.19 -c tailwind.config.cjs -o app/static/vendor/utilities.css --minify
module.exports = {
    content: ['./app/templates/**/*.html', './app/static/js/*.js'],
    darkMode: ['class', '[data-theme="dark"]'],
    theme: {
        extend: {
            fontFamily: {
                sans: ['IBM Plex Sans', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
                mono: ['IBM Plex Mono', 'ui-monospace', 'SFMono-Regular', 'monospace']
            },
            colors: {
                interactive: 'var(--cds-interactive)',
                'border-subtle': 'var(--cds-border-subtle)',
                'primary-content': 'var(--cds-text-on-color)',
                'text-primary': 'var(--cds-text-primary)',
                'text-secondary': 'var(--cds-text-secondary)',
                info: 'var(--cds-support-info)',
                canvas: 'var(--cds-background)',
                'layer-1': 'var(--cds-layer-01)',
                'layer-2': 'var(--cds-layer-02)',
                primary: {
                    DEFAULT: 'var(--cds-interactive)',
                    hover: 'var(--cds-interactive-hover)',
                    light: 'var(--cds-interactive-subtle)',
                    dark: 'var(--cds-interactive-active)'
                },
                surface: {
                    DEFAULT: 'var(--cds-layer-01)',
                    hover: 'var(--cds-layer-hover)',
                    active: 'var(--cds-layer-active)'
                },
                text: {
                    DEFAULT: 'var(--cds-text-primary)',
                    secondary: 'var(--cds-text-secondary)',
                    muted: 'var(--cds-text-helper)'
                },
                border: {
                    DEFAULT: 'var(--cds-border-subtle)',
                    strong: 'var(--cds-border-strong)'
                },
                danger: {
                    DEFAULT: 'var(--cds-support-error)',
                    bg: 'var(--cds-support-error-bg)',
                    text: 'var(--cds-support-error-text)'
                },
                success: {
                    DEFAULT: 'var(--cds-support-success)',
                    bg: 'var(--cds-support-success-bg)',
                    text: 'var(--cds-support-success-text)'
                },
                warning: {
                    DEFAULT: 'var(--cds-support-warning)',
                    hover: 'var(--cds-support-warning-hover)',
                    bg: 'var(--cds-support-warning-bg)',
                    text: 'var(--cds-support-warning-text)'
                }
            }
        }
    }
};

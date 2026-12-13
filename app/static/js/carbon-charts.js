// Carbon + Gemini dual-theme Chart.js helper
(function() {
  function readTokens() {
    const cs = getComputedStyle(document.documentElement);
    const get = (name, fallback) => (cs.getPropertyValue(name) || '').trim() || fallback;
    const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    return {
      isDark,
      surface: get('--cds-layer-01', isDark ? '#262626' : '#ffffff'),
      textPrimary: get('--cds-text-primary', isDark ? '#f4f4f4' : '#161616'),
      textSecondary: get('--cds-text-secondary', isDark ? '#c6c6c6' : '#525252'),
      textHelper: get('--cds-text-helper', isDark ? '#a8a8a8' : '#6f6f6f'),
      borderSubtle: get('--cds-border-subtle', isDark ? '#393939' : '#e0e0e0'),
      interactive: get('--cds-interactive', isDark ? '#4589ff' : '#2f54eb'),
      success: get('--cds-support-success', isDark ? '#42be65' : '#198038'),
      error: get('--cds-support-error', isDark ? '#fa4d56' : '#da1e28'),
      warning: get('--cds-support-warning', '#f1c21b'),
      tooltip: get('--cds-chart-tooltip', '#161616'),
      tooltipText: get('--cds-chart-tooltip-text', '#f4f4f4'),
      palette: get('--cds-chart-palette', '#2f54eb').split(',').map(color => color.trim())
    };
  }

  function applyChartDefaults() {
    if (!window.Chart) return;
    const t = readTokens();
    Chart.defaults.color = t.textSecondary;
    Chart.defaults.borderColor = t.borderSubtle;
    Chart.defaults.font.family = "'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
    Chart.defaults.font.size = 12;
    Chart.defaults.plugins.tooltip.backgroundColor = t.tooltip;
    Chart.defaults.plugins.tooltip.titleColor = t.tooltipText;
    Chart.defaults.plugins.tooltip.bodyColor = t.tooltipText;
    Chart.defaults.plugins.tooltip.borderColor = t.borderSubtle;
    Chart.defaults.plugins.tooltip.borderWidth = 1;
    Chart.defaults.plugins.tooltip.cornerRadius = 4;
    Chart.defaults.plugins.tooltip.padding = 10;
  }

  // Each view registers its charts once, after its canvas elements exist.
  function mount(render) {
    let charts = [];
    function refresh() {
      if (!window.Chart) return;
      charts.forEach(chart => chart.destroy());
      applyChartDefaults();
      const existing = new Set(Object.values(Chart.instances));
      render(readTokens());
      charts = Object.values(Chart.instances).filter(chart => !existing.has(chart));
    }
    document.addEventListener('DOMContentLoaded', refresh, { once: true });
    new MutationObserver(refresh).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme']
    });
  }

  window.CarbonCharts = { tokens: readTokens, applyDefaults: applyChartDefaults, mount };
})();

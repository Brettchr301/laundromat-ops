/**
 * LaundroMatOps Dashboard — Alpine.js data store and Chart.js helpers.
 */

const API_BASE = '/api/v1/dashboard';

let revenueChartInstance = null;

document.addEventListener('alpine:init', () => {
  Alpine.data('dashboard', () => ({
    // State
    customerId: 1,  // Default customer — would come from auth in production
    locations: [],
    selectedLocationId: '',
    anomalies: [],
    reconRuns: [],
    exportStart: '',
    exportEnd: '',

    // Computed-like getters
    get totalRevenue() {
      return this.locations.reduce((sum, l) => sum + (l.total_revenue || 0), 0);
    },
    get totalShrinkage() {
      return this.locations.reduce((sum, l) => sum + (l.estimated_shrinkage || 0), 0);
    },
    get totalAnomalies() {
      return this.locations.reduce((sum, l) => sum + (l.anomaly_count || 0), 0);
    },

    // Lifecycle
    async init() {
      // Set default export dates (last 30 days)
      const today = new Date();
      const thirtyAgo = new Date(today);
      thirtyAgo.setDate(thirtyAgo.getDate() - 30);
      this.exportEnd = today.toISOString().split('T')[0];
      this.exportStart = thirtyAgo.toISOString().split('T')[0];

      await this.fetchOverview();
      if (this.locations.length > 0) {
        this.selectedLocationId = this.locations[0].id;
        await this.onLocationChange();
      }
    },

    // Data fetching
    async fetchOverview() {
      try {
        const resp = await fetch(`${API_BASE}/overview?customer_id=${this.customerId}`);
        const data = await resp.json();
        this.locations = data.locations || [];
      } catch (e) {
        console.error('Failed to fetch overview:', e);
      }
    },

    async fetchLocationMetrics(locationId) {
      try {
        const resp = await fetch(
          `${API_BASE}/location/${locationId}/metrics?metric=card_revenue&granularity=monthly`
        );
        const data = await resp.json();
        this.updateRevenueChart(data.data || []);
      } catch (e) {
        console.error('Failed to fetch metrics:', e);
      }
    },

    async fetchAnomalies(locationId) {
      try {
        const resp = await fetch(`${API_BASE}/location/${locationId}/anomalies`);
        const data = await resp.json();
        this.anomalies = data.anomalies || [];
      } catch (e) {
        console.error('Failed to fetch anomalies:', e);
      }
    },

    async acknowledgeAnomaly(anomalyId) {
      try {
        await fetch(`${API_BASE}/anomaly/${anomalyId}/acknowledge`, { method: 'POST' });
        // Refresh anomalies
        if (this.selectedLocationId) {
          await this.fetchAnomalies(this.selectedLocationId);
        }
      } catch (e) {
        console.error('Failed to acknowledge anomaly:', e);
      }
    },

    async onLocationChange() {
      const id = this.selectedLocationId;
      if (!id) {
        this.anomalies = [];
        this.reconRuns = [];
        return;
      }
      await Promise.all([
        this.fetchLocationMetrics(id),
        this.fetchAnomalies(id),
      ]);
      // Recon runs — use the metrics endpoint structure; for now parse from anomalies context
      // A proper endpoint would be needed; using drill-down as a link instead
      this.reconRuns = [];
    },

    // Chart
    updateRevenueChart(dataPoints) {
      const canvas = document.getElementById('revenueChart');
      if (!canvas) return;

      const labels = dataPoints.map(d => d.period_start);
      const values = dataPoints.map(d => d.value);

      if (revenueChartInstance) {
        revenueChartInstance.data.labels = labels;
        revenueChartInstance.data.datasets[0].data = values;
        revenueChartInstance.update();
        return;
      }

      revenueChartInstance = new Chart(canvas, {
        type: 'line',
        data: {
          labels,
          datasets: [{
            label: 'Card Revenue',
            data: values,
            borderColor: '#3b82f6',
            backgroundColor: 'rgba(59, 130, 246, 0.1)',
            fill: true,
            tension: 0.3,
            pointRadius: 4,
            pointBackgroundColor: '#3b82f6',
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: true,
          plugins: {
            legend: { display: false },
          },
          scales: {
            x: {
              grid: { display: false },
            },
            y: {
              beginAtZero: false,
              ticks: {
                callback: (v) => '$' + v.toLocaleString(),
              },
            },
          },
        },
      });
    },
  }));
});

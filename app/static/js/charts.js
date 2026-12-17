// Chart.js initialization for Admin Dashboard
function initAdminDashboardCharts(endpointUrl) {
    if (typeof Chart === 'undefined') return;

    fetch(endpointUrl)
        .then(function (res) { return res.json(); })
        .then(function (data) {
            // 1. Monthly Salary Bar Chart
            const salaryCtx = document.getElementById('salaryChart');
            if (salaryCtx) {
                const monthly = data.salary_by_month || [];
                const labels = monthly.length ? monthly.map(m => m.month) : ['No Data'];
                const paidData = monthly.length ? monthly.map(m => m.paid) : [0];
                const pendingData = monthly.length ? monthly.map(m => m.pending) : [0];

                new Chart(salaryCtx, {
                    type: 'bar',
                    data: {
                        labels: labels,
                        datasets: [
                            {
                                label: 'Paid (₹)',
                                data: paidData,
                                backgroundColor: 'rgba(25, 135, 84, 0.8)',
                                borderRadius: 6
                            },
                            {
                                label: 'Pending (₹)',
                                data: pendingData,
                                backgroundColor: 'rgba(255, 193, 7, 0.85)',
                                borderRadius: 6
                            }
                        ]
                    },
                    options: {
                        responsive: true,
                        plugins: { legend: { position: 'top' } },
                        scales: { y: { beginAtZero: true } }
                    }
                });
            }

            // 2. Events by Status Doughnut Chart
            const eventsCtx = document.getElementById('eventsChart');
            if (eventsCtx) {
                const counts = data.event_counts || {};
                new Chart(eventsCtx, {
                    type: 'doughnut',
                    data: {
                        labels: Object.keys(counts),
                        datasets: [{
                            data: Object.values(counts),
                            backgroundColor: ['#0dcaf0', '#ffc107', '#198754', '#dc3545', '#6c757d'],
                            borderWidth: 2
                        }]
                    },
                    options: {
                        responsive: true,
                        plugins: { legend: { position: 'bottom' } }
                    }
                });
            }
        })
        .catch(function (err) {
            console.warn('Could not load chart data:', err);
        });
}

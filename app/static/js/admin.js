// Admin Dashboard SocketIO live updates
document.addEventListener('DOMContentLoaded', function () {
    if (typeof io === 'undefined') return;

    const socket = io();
    socket.on('connect', function () {
        socket.emit('request_dashboard_stats');
    });

    socket.on('dashboard_stats_update', function (stats) {
        const availEl = document.getElementById('stat-available-workers');
        const ongoingEl = document.getElementById('stat-ongoing-events');
        const pendingSalEl = document.getElementById('stat-pending-salary');
        const selectedEl = document.getElementById('stat-selected-workers');

        if (availEl && stats.available_workers !== undefined) availEl.textContent = stats.available_workers;
        if (ongoingEl && stats.ongoing_events !== undefined) ongoingEl.textContent = stats.ongoing_events;
        if (pendingSalEl && stats.pending_salary !== undefined) pendingSalEl.textContent = stats.pending_salary + ' pending payouts';
        if (selectedEl && stats.pending_invitations !== undefined) selectedEl.textContent = stats.pending_invitations;
    });

    socket.on('booking_updated', function () {
        socket.emit('request_dashboard_stats');
    });
});

// Worker Portal SocketIO Real-time Notifications
document.addEventListener('DOMContentLoaded', function () {
    if (typeof io === 'undefined' || !window.WORKER_ID) return;

    const socket = io();
    socket.on('connect', function () {
        socket.emit('join_worker_room', { worker_id: window.WORKER_ID });
    });

    socket.on('new_notification', function (data) {
        const container = document.createElement('div');
        container.className = 'alert alert-warning alert-dismissible fade show shadow position-fixed';
        container.style.cssText = 'bottom: 20px; right: 20px; z-index: 9999; max-width: 340px;';
        container.innerHTML =
            '<strong><i class="fas fa-bell me-1"></i> ' + (data.title || 'Notification') + '</strong>' +
            '<div class="small mt-1">' + (data.message || '') + '</div>' +
            '<button type="button" class="btn-close" data-bs-dismiss="alert"></button>';
        document.body.appendChild(container);
    });
});

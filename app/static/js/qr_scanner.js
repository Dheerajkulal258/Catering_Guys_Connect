// Mobile / Webcam QR Code Scanner for Worker Attendance
document.addEventListener('DOMContentLoaded', function () {
    const toggleBtn = document.getElementById('toggleScannerBtn');
    const readerEl = document.getElementById('qr-reader');
    const statusEl = document.getElementById('qr-status');
    if (!toggleBtn || !readerEl) return;

    let scanner = null;
    let scanning = false;

    function stopScanner() {
        if (scanner && scanning) {
            scanner.stop().then(function () {
                scanner.clear();
                scanning = false;
                readerEl.style.display = 'none';
                toggleBtn.innerHTML = '<i class="fas fa-camera me-1"></i> Start Camera Scan';
            }).catch(function () {
                scanning = false;
                readerEl.style.display = 'none';
            });
        }
    }

    toggleBtn.addEventListener('click', function () {
        if (scanning) {
            stopScanner();
            return;
        }
        if (typeof Html5Qrcode === 'undefined') {
            statusEl.textContent = 'QR scanner library failed to load. Check internet connection.';
            return;
        }

        readerEl.style.display = 'block';
        toggleBtn.innerHTML = '<i class="fas fa-stop me-1"></i> Stop Camera';
        statusEl.textContent = 'Point your camera at the Event QR Code…';

        scanner = new Html5Qrcode('qr-reader');
        scanner.start(
            { facingMode: 'environment' },
            { fps: 10, qrbox: { width: 250, height: 250 } },
            function (decodedText) {
                stopScanner();
                statusEl.textContent = 'QR scanned! Redirecting…';
                if (decodedText.includes('/attendance/scan/')) {
                    window.location.href = decodedText;
                } else {
                    try {
                        const parsed = JSON.parse(decodedText);
                        if (parsed.event_id) {
                            window.location.href = '/attendance/scan/' + encodeURIComponent(parsed.event_id);
                            return;
                        }
                    } catch (e) {}
                    window.location.href = '/attendance/scan/' + encodeURIComponent(decodedText.trim());
                }
            },
            function () {}
        ).then(function () {
            scanning = true;
        }).catch(function (err) {
            readerEl.style.display = 'none';
            toggleBtn.innerHTML = '<i class="fas fa-camera me-1"></i> Start Camera Scan';
            statusEl.textContent = 'Camera unavailable: ' + err;
        });
    });
});

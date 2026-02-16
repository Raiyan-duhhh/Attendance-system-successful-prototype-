document.addEventListener('DOMContentLoaded', () => {
    const video = document.getElementById('video-feed');
    const canvas = document.getElementById('capture-canvas');
    const overlayCanvas = document.getElementById('overlay-canvas');
    const statusBox = document.getElementById('status-box');
    const scanLine = document.getElementById('scan-line');
    const ctx = canvas.getContext('2d');
    const overlayCtx = overlayCanvas.getContext('2d');

    let isProcessing = false;
    let messageTimeout;
    let animationFrame;
    let recognizedNames = new Set(); // Track who we've welcomed this session
    let userCooldowns = {};  // { name: timestamp } — skip re-processing during cooldown
    const COOLDOWN_MS = 60000;  // 60 second cooldown after attendance is logged

    // Status update helper
    function setStatus(message, type = 'scanning') {
        const icons = {
            scanning: '<i class="fas fa-search"></i>',
            success: '<i class="fas fa-check-circle"></i>',
            warning: '<i class="fas fa-exclamation-triangle"></i>',
            error: '<i class="fas fa-times-circle"></i>'
        };
        statusBox.innerHTML = `<span class="status-text status-${type}">${icons[type]} ${message}</span>`;
    }

    // 1. Initialize Webcam
    async function initCamera() {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                video: {
                    width: { ideal: 640 },
                    height: { ideal: 480 },
                    facingMode: "user"
                }
            });
            video.srcObject = stream;
            video.onloadedmetadata = () => {
                video.play();
                // Sync canvas sizes with actual video dimensions
                syncCanvasSizes();
                setStatus('SCANNING FOR FACES...', 'scanning');
            };

            // Also sync on resize
            window.addEventListener('resize', syncCanvasSizes);
        } catch (err) {
            console.error("Camera access denied:", err);
            setStatus('CAMERA ERROR: ' + err.message, 'error');
        }
    }

    // Sync overlay canvas to match video display size
    function syncCanvasSizes() {
        const videoRect = video.getBoundingClientRect();
        overlayCanvas.width = video.videoWidth;
        overlayCanvas.height = video.videoHeight;
        overlayCanvas.style.width = videoRect.width + 'px';
        overlayCanvas.style.height = videoRect.height + 'px';
    }

    // 2. Capture & Send Frame
    function sendFrame() {
        if (isProcessing) return;
        if (video.videoWidth === 0 || video.videoHeight === 0) return;

        isProcessing = true;

        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

        const dataURL = canvas.toDataURL('image/jpeg', 0.5);

        fetch('/process-frame', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image: dataURL })
        })
            .then(response => response.json())
            .then(data => handleResponse(data))
            .catch(err => {
                console.error("Frame processing error:", err);
                // Don't show error to user immediately to avoid flickering on dropped frames
            })
            .finally(() => {
                isProcessing = false;
            });
    }

    // ... (rest of the code) ...

    // 3. Draw Face Detection UI
    function drawFaceHUD(face, index) {
        const [top, right, bottom, left] = face.box;
        const width = right - left;
        const height = bottom - top;
        const isKnown = face.name !== "Unknown";

        const primaryColor = isKnown ? '#00ff88' : '#ff6b6b';
        const secondaryColor = isKnown ? 'rgba(0, 255, 136, 0.1)' : 'rgba(255, 107, 107, 0.1)';
        const glowColor = isKnown ? 'rgba(0, 255, 136, 0.5)' : 'rgba(255, 107, 107, 0.5)';

        // Pulsing glow effect
        const pulse = Math.sin(Date.now() / 200) * 0.3 + 0.7;

        // Semi-transparent fill
        overlayCtx.fillStyle = secondaryColor;
        overlayCtx.fillRect(left, top, width, height);

        // Corner brackets with glow
        overlayCtx.strokeStyle = primaryColor;
        overlayCtx.lineWidth = 3;
        overlayCtx.shadowColor = glowColor;
        overlayCtx.shadowBlur = 10 * pulse;

        const cornerLength = Math.min(40, width * 0.25, height * 0.25);
        const cornerOffset = 5;

        // Top-Left Corner
        overlayCtx.beginPath();
        overlayCtx.moveTo(left - cornerOffset, top + cornerLength);
        overlayCtx.lineTo(left - cornerOffset, top - cornerOffset);
        overlayCtx.lineTo(left + cornerLength, top - cornerOffset);
        overlayCtx.stroke();

        // Top-Right Corner
        overlayCtx.beginPath();
        overlayCtx.moveTo(right - cornerLength, top - cornerOffset);
        overlayCtx.lineTo(right + cornerOffset, top - cornerOffset);
        overlayCtx.lineTo(right + cornerOffset, top + cornerLength);
        overlayCtx.stroke();

        // Bottom-Right Corner
        overlayCtx.beginPath();
        overlayCtx.moveTo(right + cornerOffset, bottom - cornerLength);
        overlayCtx.lineTo(right + cornerOffset, bottom + cornerOffset);
        overlayCtx.lineTo(right - cornerLength, bottom + cornerOffset);
        overlayCtx.stroke();

        // Bottom-Left Corner
        overlayCtx.beginPath();
        overlayCtx.moveTo(left + cornerLength, bottom + cornerOffset);
        overlayCtx.lineTo(left - cornerOffset, bottom + cornerOffset);
        overlayCtx.lineTo(left - cornerOffset, bottom - cornerLength);
        overlayCtx.stroke();

        // Reset shadow
        overlayCtx.shadowBlur = 0;

        // Scanning lines inside box
        if (!isKnown) {
            overlayCtx.strokeStyle = 'rgba(255, 107, 107, 0.3)';
            overlayCtx.lineWidth = 1;
            for (let y = top; y < bottom; y += 8) {
                overlayCtx.beginPath();
                overlayCtx.moveTo(left, y);
                overlayCtx.lineTo(right, y);
                overlayCtx.stroke();
            }
        }

        // Name Label
        const text = isKnown ? face.name.toUpperCase() : 'SCANNING...';
        overlayCtx.font = 'bold 16px "Segoe UI", Arial, sans-serif';
        const textMetrics = overlayCtx.measureText(text);
        const labelWidth = textMetrics.width + 30;
        const labelHeight = 28;
        const labelX = left + (width - labelWidth) / 2;
        const labelY = top - labelHeight - 10;

        // Label background
        overlayCtx.fillStyle = primaryColor;
        overlayCtx.shadowColor = glowColor;
        overlayCtx.shadowBlur = 15;
        roundRect(overlayCtx, labelX, labelY, labelWidth, labelHeight, 5);
        overlayCtx.fill();
        overlayCtx.shadowBlur = 0;

        // Label text
        overlayCtx.fillStyle = '#000';
        overlayCtx.textAlign = 'center';
        overlayCtx.textBaseline = 'middle';
        overlayCtx.fillText(text, left + width / 2, labelY + labelHeight / 2);
        overlayCtx.textAlign = 'left';

        // Confidence indicator (if known)
        if (isKnown && face.distance) {
            const confidence = Math.round((1 - face.distance) * 100);
            overlayCtx.font = '12px "Courier New", monospace';
            overlayCtx.fillStyle = 'rgba(255,255,255,0.7)';
            overlayCtx.fillText(`${confidence}% MATCH`, left, bottom + 20);
        }
    }

    // Helper: Rounded rectangle
    function roundRect(ctx, x, y, w, h, r) {
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.lineTo(x + w - r, y);
        ctx.quadraticCurveTo(x + w, y, x + w, y + r);
        ctx.lineTo(x + w, y + h - r);
        ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
        ctx.lineTo(x + r, y + h);
        ctx.quadraticCurveTo(x, y + h, x, y + h - r);
        ctx.lineTo(x, y + r);
        ctx.quadraticCurveTo(x, y, x + r, y);
        ctx.closePath();
    }

    // 4. Handle API Response
    function handleResponse(data) {
        // Clear overlay
        overlayCtx.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);

        if (data.status !== 'success') {
            setStatus('PROCESSING ERROR', 'error');
            return;
        }

        if (data.faces.length === 0) {
            setStatus('SCANNING FOR FACES...', 'scanning');
            return;
        }

        // Draw HUD for each face
        data.faces.forEach((face, i) => drawFaceHUD(face, i));

        // Process recognized faces
        const knownFaces = data.faces.filter(f => f.name !== "Unknown");

        if (messageTimeout) clearTimeout(messageTimeout);

        if (knownFaces.length > 0) {
            const newFaces = knownFaces.filter(f => !recognizedNames.has(f.name));

            if (newFaces.length > 0) {
                newFaces.forEach(f => recognizedNames.add(f.name));
                const names = newFaces.map(f => f.name).join(", ");

                // Use the action + attendance_status from the backend
                const face = newFaces[0];
                const action = face.action;
                const attStatus = face.attendance_status || '';

                // Set cooldown for this user so we don't spam the backend
                newFaces.forEach(f => { userCooldowns[f.name] = Date.now(); });

                if (action === 'checked_in') {
                    if (attStatus === 'Grace Period') {
                        setStatus(`${names.toUpperCase()} ✓ CHECKED IN · GRACE PERIOD`, 'warning');
                    } else if (attStatus === 'Late') {
                        setStatus(`${names.toUpperCase()} ✓ CHECKED IN · LATE`, 'warning');
                    } else {
                        setStatus(`WELCOME, ${names.toUpperCase()}! ✓ ON TIME`, 'success');
                    }
                } else if (action === 'checked_out') {
                    if (attStatus === 'Left Early') {
                        setStatus(`${names.toUpperCase()} ✓ CHECKED OUT · LEFT EARLY`, 'warning');
                    } else {
                        setStatus(`GOODBYE, ${names.toUpperCase()}! ✓ CHECKED OUT`, 'success');
                    }
                } else if (action === 'already_checked_in') {
                    setStatus(`${names.toUpperCase()} — ALREADY CHECKED IN ✓`, 'success');
                } else if (action === 'holiday') {
                    setStatus(`TODAY IS A HOLIDAY — ${attStatus.toUpperCase()}`, 'warning');
                } else if (action === 'already_done') {
                    setStatus(`${names.toUpperCase()} — ALREADY DONE FOR TODAY`, 'success');
                } else {
                    setStatus(`WELCOME, ${names.toUpperCase()}! ✓ ATTENDANCE MARKED`, 'success');
                }

                // Play success sound effect (optional)
                playSuccessSound();

                // Flash effect
                flashSuccess();
            } else {
                const names = knownFaces.map(f => f.name).join(", ");
                const firstAction = knownFaces[0].action;
                if (firstAction === 'checked_out') {
                    setStatus(`${names.toUpperCase()} — CHECKED OUT ✓`, 'success');
                } else if (firstAction === 'already_done') {
                    setStatus(`${names.toUpperCase()} — DONE FOR TODAY`, 'success');
                } else {
                    setStatus(`${names.toUpperCase()} — ALREADY CHECKED IN`, 'success');
                }
            }

            messageTimeout = setTimeout(() => {
                setStatus('SCANNING FOR FACES...', 'scanning');
            }, 4000);
        } else {
            setStatus('FACE NOT RECOGNIZED - PLEASE REGISTER', 'warning');
            messageTimeout = setTimeout(() => {
                setStatus('SCANNING FOR FACES...', 'scanning');
            }, 3000);
        }
    }

    // Visual feedback effects
    function flashSuccess() {
        const flash = document.createElement('div');
        flash.style.cssText = `
            position: fixed; top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(0, 255, 136, 0.2);
            pointer-events: none; z-index: 9999;
            animation: flashFade 0.5s ease-out forwards;
        `;
        document.body.appendChild(flash);
        setTimeout(() => flash.remove(), 500);
    }

    function playSuccessSound() {
        // Create a simple beep using Web Audio API
        try {
            const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            const oscillator = audioCtx.createOscillator();
            const gainNode = audioCtx.createGain();

            oscillator.connect(gainNode);
            gainNode.connect(audioCtx.destination);

            oscillator.frequency.value = 880;
            oscillator.type = 'sine';
            gainNode.gain.value = 0.1;

            oscillator.start();
            oscillator.stop(audioCtx.currentTime + 0.15);
        } catch (e) {
            // Audio not supported, ignore
        }
    }

    // Add flash animation CSS
    const style = document.createElement('style');
    style.textContent = `
        @keyframes flashFade {
            0% { opacity: 1; }
            100% { opacity: 0; }
        }
    `;
    document.head.appendChild(style);

    // Clear recognized names every 5 minutes (for re-welcoming)
    setInterval(() => {
        recognizedNames.clear();
        // Also clean up expired cooldowns
        const now = Date.now();
        for (const name in userCooldowns) {
            if (now - userCooldowns[name] > COOLDOWN_MS) {
                delete userCooldowns[name];
            }
        }
    }, 300000);

    // Initialize
    initCamera();
    setInterval(sendFrame, 1200);
});

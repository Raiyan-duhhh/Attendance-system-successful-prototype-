document.addEventListener('DOMContentLoaded', () => {
    console.log('Face Recognition Attendance System Loaded');
    
    // Auto-dismiss alerts after 5 seconds
    setTimeout(() => {
        const alerts = document.querySelectorAll('.alert');
        alerts.forEach(alert => {
            if (alert.classList.contains('alert-dismissible')) {
                alert.classList.remove('show');
                setTimeout(() => alert.remove(), 300);
            }
        });
    }, 5000);

    // Registration page elements
    const videoReg = document.getElementById('video-feed');
    const canvasReg = document.getElementById('canvas');
    const captureBtnReg = document.getElementById('capture-face-btn');
    const submitBtnReg = document.getElementById('submit-btn');
    const captureStatusReg = document.getElementById('capture-status');
    const faceImageInputReg = document.getElementById('face-image-data');

    // Check-in page elements
    const videoIn = document.getElementById('video-feed-in');
    const canvasIn = document.getElementById('canvas-in');
    const checkInBtn = document.getElementById('check-in-btn');
    const messageIn = document.getElementById('message-in');

    // Check-out page elements
    const videoOut = document.getElementById('video-feed-out');
    const canvasOut = document.getElementById('canvas-out');
    const checkOutBtn = document.getElementById('check-out-btn');
    const messageOut = document.getElementById('message-out');

    // Result elements
    const resultArea = document.getElementById('result-area');
    const resultProfilePic = document.getElementById('result-profile-pic');
    const resultName = document.getElementById('result-name');
    const resultMessage = document.getElementById('result-message');

    let streamIn = null;
    let streamOut = null;

    // --- REGISTRATION PAGE ---
    if (videoReg) {
        startWebcam(videoReg);
    }

    if (captureBtnReg && canvasReg) {
        captureBtnReg.addEventListener('click', () => {
            canvasReg.width = videoReg.videoWidth || 640;
            canvasReg.height = videoReg.videoHeight || 480;
            
            const context = canvasReg.getContext('2d');
            context.drawImage(videoReg, 0, 0, canvasReg.width, canvasReg.height);
            
            const imageData = canvasReg.toDataURL('image/jpeg', 0.9);
            faceImageInputReg.value = imageData;
            
            submitBtnReg.disabled = false;
            captureStatusReg.textContent = "✅ Face captured successfully! You can now complete registration.";
            captureStatusReg.style.color = "green";
        });
    }

    // --- ATTENDANCE PAGE WITH TABS ---
    if (videoIn || videoOut) {
        if (videoIn) {
            startWebcam(videoIn).then(stream => { streamIn = stream; });
        }

        // Bootstrap 4 tab event handling
        $('#checkin-tab').on('shown.bs.tab', function () {
            if (streamOut) {
                streamOut.getTracks().forEach(track => track.stop());
                streamOut = null;
            }
            if (videoIn && !streamIn) {
                startWebcam(videoIn).then(stream => { streamIn = stream; });
            }
        });

        $('#checkout-tab').on('shown.bs.tab', function () {
            if (streamIn) {
                streamIn.getTracks().forEach(track => track.stop());
                streamIn = null;
            }
            if (videoOut && !streamOut) {
                startWebcam(videoOut).then(stream => { streamOut = stream; });
            }
        });
    }

    // --- CHECK-IN BUTTON ---
    if (checkInBtn && canvasIn) {
        checkInBtn.addEventListener('click', async () => {
            await markAttendance(videoIn, canvasIn, messageIn, 'check_in');
        });
    }

    // --- CHECK-OUT BUTTON ---
    if (checkOutBtn && canvasOut) {
        checkOutBtn.addEventListener('click', async () => {
            await markAttendance(videoOut, canvasOut, messageOut, 'check_out');
        });
    }

    // --- HELPER FUNCTIONS ---

    function startWebcam(videoElement) {
        return navigator.mediaDevices.getUserMedia({ 
            video: { width: { ideal: 640 }, height: { ideal: 480 } }
        })
        .then(stream => {
            videoElement.srcObject = stream;
            videoElement.play();
            return stream;
        })
        .catch(err => {
            console.error("Webcam error:", err);
            alert("Please allow webcam access.");
            return null;
        });
    }

    async function markAttendance(video, canvas, messageElement, type) {
        try {
            messageElement.innerHTML = '<div class="spinner-border text-primary" role="status"><span class="sr-only">Processing...</span></div>';
            
            canvas.width = video.videoWidth || 640;
            canvas.height = video.videoHeight || 480;
            const context = canvas.getContext('2d');
            context.drawImage(video, 0, 0, canvas.width, canvas.height);
            
            const imageData = canvas.toDataURL('image/jpeg', 0.9);
            
            const response = await fetch('/mark_attendance', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ image: imageData, type: type })
            });

            const result = await response.json();
            
            // Show result
            if (result.status === 'success') {
                messageElement.innerHTML = `<div class="alert alert-success"><i class="fas fa-check-circle"></i> ${result.message}</div>`;
            } else if (result.status === 'info') {
                messageElement.innerHTML = `<div class="alert alert-info"><i class="fas fa-info-circle"></i> ${result.message}</div>`;
            } else {
                messageElement.innerHTML = `<div class="alert alert-danger"><i class="fas fa-exclamation-triangle"></i> ${result.message}</div>`;
            }

            // Show profile if available
            if (result.profile_pic && resultArea) {
                resultProfilePic.src = result.profile_pic;
                resultName.textContent = result.user;
                resultMessage.textContent = result.message;
                resultArea.style.display = 'block';
            }
            
        } catch (error) {
            console.error('Attendance error:', error);
            messageElement.innerHTML = '<div class="alert alert-danger"><i class="fas fa-exclamation-triangle"></i> Error processing attendance. Please try again.</div>';
        }
    }
});

// Utility function to show loading spinner
function showLoading() {
    const spinner = document.querySelector('.loading-spinner');
    if (spinner) {
        spinner.style.display = 'block';
    }
}

// Utility function to hide loading spinner
function hideLoading() {
    const spinner = document.querySelector('.loading-spinner');
    if (spinner) {
        spinner.style.display = 'none';
    }
}
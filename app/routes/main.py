from flask import Blueprint, render_template, request, jsonify
import face_recognition
import numpy as np
import base64
import cv2

main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def index():
    return render_template('index.html')

@main_bp.route('/check-face-pose', methods=['POST'])
def check_face_pose():
    data = request.json
    image_data = data.get('image')
    target_pose = data.get('pose', 'center') # center, left, right, up, down (up/down ignored for now)
    
    if not image_data:
        return jsonify(status="error", message="No image data")

    try:
        # Decode
        if ',' in image_data:
            image_data = image_data.split(',')[1]
        image_bytes = base64.b64decode(image_data)
        nparr = np.frombuffer(image_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        rgb_frame = np.ascontiguousarray(frame[:, :, ::-1])
    except Exception:
        return jsonify(status="error", message="Image decode failed")

    # Detect Landmarks
    try:
        landmarks_list = face_recognition.face_landmarks(rgb_frame)
    except Exception as e:
        print(f"Landmark Error: {e}")
        return jsonify(status="retry", message="Detection Error")

    print(f"DEBUG Pose: Found {len(landmarks_list)} faces")

    if not landmarks_list:
        return jsonify(status="retry", message="No face detected. Look at camera.")
    
    if len(landmarks_list) > 1:
        return jsonify(status="retry", message="Multiple faces detected. One person only.")

    landmarks = landmarks_list[0]
    
    # Calculate Pose
    # Points:
    # left_eye is user's left eye (Image Right usually if not mirrored, but coords act normally)
    # Check X coords:
    # If standard orientation: RightEye(User) < Nose < LeftEye(User)
    
    left_eye_pts = landmarks['left_eye']
    right_eye_pts = landmarks['right_eye']
    nose_tip_pts = landmarks['nose_tip']
    
    # centroids
    left_x = np.mean([p[0] for p in left_eye_pts])
    right_x = np.mean([p[0] for p in right_eye_pts])
    nose_x = np.mean([p[0] for p in nose_tip_pts])
    
    # Distances
    # dist_l = left_x - nose_x  (Gap to "User Left Eye" on Image Right)
    # dist_r = nose_x - right_x (Gap to "User Right Eye" on Image Left)
    
    dist_l = left_x - nose_x
    dist_r = nose_x - right_x
    
    # Avoid div by zero
    if dist_r == 0: dist_r = 0.001
    
    ratio = dist_l / dist_r
    
    detected_pose = "center"
    if ratio < 0.6: # Nose closer to Left Eye (Image Right) -> Turning Left (User's Left)
        detected_pose = "left"
    elif ratio > 1.6: # Nose closer to Right Eye (Image Left) -> Turning Right
        detected_pose = "right"
        
    # Validation logic
    match = False
    msg = ""
    
    if target_pose == 'center':
        if 0.6 <= ratio <= 1.6:
            match = True
            msg = "Perfect! Hold still..."
        else:
            msg = f"Look Straight (Detected: {detected_pose})"
            
    elif target_pose == 'left':
        if detected_pose == 'left':
            match = True
            msg = "Good angle!"
        else:
            msg = "Turn Head Left"
            
    elif target_pose == 'right':
        if detected_pose == 'right':
            match = True
            msg = "Good angle!"
        else:
            msg = "Turn Head Right"
            
    else:
        # For up/down or others, just accept existence for now
        match = True
        msg = "Captured"

    return jsonify(
        status="success" if match else "retry", 
        message=msg,
        pose_data={
            "ratio": float(ratio), 
            "detected": detected_pose
        }
    )

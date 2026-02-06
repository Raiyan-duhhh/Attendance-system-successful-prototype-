import cv2
import numpy as np
import base64
import face_recognition
from datetime import datetime, date
from flask import Blueprint, render_template, request, jsonify
from app import db
from app.models.user import User, Encoding, Attendance

attendance_bp = Blueprint('attendance', __name__)

# --- In-Memory Cache for Face Encodings (Critical for Performance) ---
# Structure: { user_id: [encoding_1, encoding_2, ...], ... }
known_face_encodings_cache = {}
known_face_ids_cache = [] # Parallel list for flattened usage with face_recognition
known_face_metadata_cache = [] # Parallel list storing user_id

def reload_face_cache():
    """Refreshes the in-memory cache from the database."""
    global known_face_encodings_cache, known_face_ids_cache, known_face_metadata_cache
    
    users = User.query.all()
    temp_encodings = []
    temp_metadata = []
    
    # Reset dict
    known_face_encodings_cache = {}

    all_encodings = Encoding.query.all()
    for enc in all_encodings:
        # Populate Dictionary
        if enc.user_id not in known_face_encodings_cache:
            known_face_encodings_cache[enc.user_id] = []
        known_face_encodings_cache[enc.user_id].append(enc.encoding_data)
        
        # Populate Flattened Lists for search
        temp_encodings.append(enc.encoding_data)
        temp_metadata.append(enc.user_id)
            
    known_face_ids_cache = temp_encodings
    known_face_metadata_cache = temp_metadata
    print(f"Face Cache Updated: {len(known_face_ids_cache)} encodings loaded.")

# Initial load (in a real app, you might use @before_first_request or similar)
# We'll call this lazily or let the first request trigger it if empty.

@attendance_bp.route('/live-attendance')
def kiosk():
    return render_template('kiosk.html')

@attendance_bp.route('/process-frame', methods=['POST'])
def process_frame():
    # Lazy load cache if empty
    if not known_face_ids_cache:
        reload_face_cache()

    data = request.json
    image_data = data.get('image')
    
    if not image_data:
        return jsonify(status="error", message="No image data"), 400

    # 1. Decode Image
    try:
        # Remove header if present (data:image/jpeg;base64,...)
        if ',' in image_data:
            image_data = image_data.split(',')[1]
        
        image_bytes = base64.b64decode(image_data)
        nparr = np.frombuffer(image_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    except Exception as e:
        return jsonify(status="error", message="Failed to decode image"), 400

    # 2. Optimization: Use full resolution for better accuracy
    # small_frame = cv2.resize(frame, (0, 0), fx=0.5, fy=0.5) 
    # Using full frame instead of resizing for maximum accuracy
    # Ensure C-contiguous array for dlib compatibility
    rgb_frame = np.ascontiguousarray(frame[:, :, ::-1])

    # 3. Detect Faces
    face_locations = face_recognition.face_locations(rgb_frame)
    face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)

    print(f"DEBUG: Found {len(face_locations)} faces. Locations: {face_locations}") # User Debug Log

    detected_users = []

    for (top, right, bottom, left), face_encoding in zip(face_locations, face_encodings):
        # No scaling needed
        box = [top, right, bottom, left]
        
        # Check if we know any faces at all
        if not known_face_ids_cache:
            detected_users.append({'name': "Unknown", 'distance': 1.0, 'box': box})
            continue

        # Compare with all known faces
        # tolerance=0.5 is standard, but we'll use distance for finer control
        face_distances = face_recognition.face_distance(known_face_ids_cache, face_encoding)
        
        best_match_index = np.argmin(face_distances)
        min_distance = face_distances[best_match_index]

        if min_distance < 0.6: # General match threshold
            user_id = known_face_metadata_cache[best_match_index]
            user = User.query.get(user_id)
            
            if user:
                detected_name = user.name
                
                # --- Dynamic Learning (The "FaceID" Logic) ---
                if min_distance < 0.4: # High confidence match
                    update_dynamic_learning(user.id, face_encoding)
                
                # --- Log Attendance ---
                log_attendance_if_needed(user)

                detected_users.append({'name': detected_name, 'distance': float(min_distance), 'box': box})
            else:
                 # Orphaned encoding
                 detected_users.append({'name': "Unknown", 'distance': float(min_distance), 'box': box})
        else:
            detected_users.append({'name': "Unknown", 'distance': float(min_distance), 'box': box})

    return jsonify(status="success", faces=detected_users)

def update_dynamic_learning(user_id, new_encoding):
    """
    Adds new encoding to DB if under limit.
    If full, FIFO (First-In-First-Out).
    """
    # Check current count
    count = Encoding.query.filter_by(user_id=user_id).count()
    
    if count >= 15:
        # Remove oldest
        oldest = Encoding.query.filter_by(user_id=user_id).order_by(Encoding.created_at.asc()).first()
        if oldest:
            db.session.delete(oldest)
    
    # Add new
    new_enc_obj = Encoding(user_id=user_id, encoding_data=new_encoding)
    db.session.add(new_enc_obj)
    db.session.commit()
    
    # Update cache (incremental update to avoid full reload)
    global known_face_encodings_cache, known_face_ids_cache, known_face_metadata_cache
    known_face_ids_cache.append(new_encoding)
    known_face_metadata_cache.append(user_id)
    # console debug
    print(f"Dynamic Learning: Updated face model for User ID {user_id}")

def log_attendance_if_needed(user):
    today = date.today()
    # Check if already logged today
    existing = Attendance.query.filter_by(user_id=user.id, date=today).first()
    
    if not existing:
        now = datetime.now()
        # Simple logic: Late if after 9:30 AM
        status = 'Late' if now.hour > 9 or (now.hour == 9 and now.minute > 30) else 'On Time'
        
        new_record = Attendance(user_id=user.id, date=today, status=status)
        db.session.add(new_record)
        db.session.commit()
        print(f"Attendance Logged: {user.name} - {status}")

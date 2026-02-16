import cv2
import numpy as np
import base64
import face_recognition
from datetime import datetime, date
from flask import Blueprint, render_template, request, jsonify
from flask_wtf.csrf import CSRFProtect
from app import db, csrf
from app.models.user import User, Encoding, Attendance, Settings, Holiday

attendance_bp = Blueprint('attendance', __name__)

# Exempt API endpoints from CSRF (they use JS fetch, not HTML forms)
csrf.exempt(attendance_bp)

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

    # 2. Optimization: Resize frame of video to 1/4 size for faster face recognition processing
    small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)

    # Convert the image from BGR color (which OpenCV uses) to RGB color (which face_recognition uses)
    rgb_small_frame = np.ascontiguousarray(small_frame[:, :, ::-1])

    # 3. Detect Faces
    # Find all the faces and face encodings in the current frame of video
    face_locations = face_recognition.face_locations(rgb_small_frame)
    face_encodings = face_recognition.face_encodings(rgb_small_frame, face_locations)

    print(f"DEBUG: Found {len(face_locations)} faces.") 

    detected_users = []

    for (top, right, bottom, left), face_encoding in zip(face_locations, face_encodings):
        # Scale back up face locations since the frame we detected in was scaled to 1/4 size
        top *= 4
        right *= 4
        bottom *= 4
        left *= 4
        
        box = [top, right, bottom, left]
        
        # Check if we know any faces at all
        if not known_face_ids_cache:
            detected_users.append({'name': "Unknown", 'distance': 1.0, 'box': box, 'action': None})
            continue

        # Compare with all known faces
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
                result = log_attendance_if_needed(user)

                detected_users.append({'name': detected_name, 'distance': float(min_distance), 'box': box, 'action': result['action'], 'attendance_status': result['status']})
            else:
                 # Orphaned encoding
                 detected_users.append({'name': "Unknown", 'distance': float(min_distance), 'box': box, 'action': None})
        else:
            detected_users.append({'name': "Unknown", 'distance': float(min_distance), 'box': box, 'action': None})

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

def _get_setting(key, default):
    """Helper to read a setting value as (hour, minute) tuple."""
    s = Settings.query.filter_by(key=key).first()
    time_str = s.value if s else default
    h, m = map(int, time_str.split(':'))
    return h, m

def _time_before(now, hour, minute):
    """True if now is strictly before hour:minute."""
    return now.hour < hour or (now.hour == hour and now.minute < minute)

def _time_after_or_eq(now, hour, minute):
    """True if now is at or after hour:minute."""
    return now.hour > hour or (now.hour == hour and now.minute >= minute)

def log_attendance_if_needed(user):
    """
    Check-in logic (morning):
      Before college_start     → 'On Time'
      college_start – grace_end → 'Grace Period'
      After grace_end           → 'Late'

    Check-out logic (evening):
      Before college_end  → 'Left Early'
      college_end – extended_end → 'On Time'
      After extended_end  → 'Extended'

    Returns dict: { 'action': str, 'status': str }
    """
    today = date.today()
    
    # Check if today is a non-working holiday
    holiday = Holiday.query.filter_by(date=today).first()
    if holiday and not holiday.is_working_day:
        return {'action': 'holiday', 'status': holiday.reason}
    
    existing = Attendance.query.filter_by(user_id=user.id, date=today).first()
    
    if not existing:
        # ── CHECK IN ──
        now = datetime.now()
        
        cs_h, cs_m = _get_setting('college_start', '09:30')
        ge_h, ge_m = _get_setting('grace_end', '09:45')
        
        if _time_before(now, cs_h, cs_m):
            status = 'On Time'
        elif _time_before(now, ge_h, ge_m):
            status = 'Grace Period'
        else:
            status = 'Late'
        
        new_record = Attendance(user_id=user.id, date=today, timestamp=now, status=status)
        db.session.add(new_record)
        db.session.commit()
        print(f"Attendance: {user.name} CHECK IN - {status}")
        return {'action': 'checked_in', 'status': status}
    
    elif existing.check_out is None:
        # ── CHECK OUT ──
        now = datetime.now()
        
        # Read configurable minimum gap (default 30 minutes)
        gap_setting = Settings.query.filter_by(key='min_checkout_gap').first()
        min_gap_minutes = int(gap_setting.value) if gap_setting else 30
        elapsed = (now - existing.timestamp).total_seconds() / 60
        if elapsed < min_gap_minutes:
            return {'action': 'already_checked_in', 'status': existing.status}
        
        ce_h, ce_m = _get_setting('college_end', '16:10')
        ee_h, ee_m = _get_setting('extended_end', '17:00')
        
        if _time_before(now, ce_h, ce_m):
            co_status = 'Left Early'
        elif _time_before(now, ee_h, ee_m) or (now.hour == ee_h and now.minute == ee_m):
            co_status = 'On Time'
        else:
            co_status = 'Extended'
        
        existing.check_out = now
        existing.check_out_status = co_status
        db.session.commit()
        print(f"Attendance: {user.name} CHECK OUT - {co_status}")
        return {'action': 'checked_out', 'status': co_status}
    
    else:
        # Already done for today
        return {'action': 'already_done', 'status': existing.status}

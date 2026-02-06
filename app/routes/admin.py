import face_recognition
import numpy as np
import csv
import base64
import cv2
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, flash, Response
from app import db
from app.models.user import User, Encoding, Attendance

admin_bp = Blueprint('admin', __name__)

@admin_bp.route('/admin')
def dashboard():
    users = User.query.all()
    # Count today's unique attendance
    today = date.today()
    today_attendance = db.session.query(Attendance.user_id).filter(
        Attendance.date == today
    ).distinct().count()
    return render_template('admin_dashboard.html', users=users, today_present=today_attendance)

@admin_bp.route('/admin/add-staff', methods=['POST'])
def add_staff():
    # 1. Get Form Data
    name = request.form.get('name')
    position = request.form.get('position')
    photo_file = request.files.get('photo') # Uploaded file
    photo_base64 = request.form.get('photo_base64') # Captured from webcam

    if not name:
        flash('Name is required!', 'danger')
        return redirect(url_for('admin.dashboard'))

    image = None

    # 2. Process the Photo (Hybrid Approach)
    try:
        if photo_file and photo_file.filename != '':
            # Method 1: Process File Upload
            image = face_recognition.load_image_file(photo_file)
        
        elif photo_base64:
            # Method 2: Process Webcam Capture (Base64)
            try:
                # Remove header if present (data:image/jpeg;base64,...)
                if ',' in photo_base64:
                    header, encoded = photo_base64.split(',', 1)
                else:
                    encoded = photo_base64
                    
                # Decode and convert to NumPy array
                image_bytes = base64.b64decode(encoded)
                nparr = np.frombuffer(image_bytes, np.uint8)
                img_cv2 = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                
                # Convert BGR (OpenCV) to RGB (face_recognition)
                image = cv2.cvtColor(img_cv2, cv2.COLOR_BGR2RGB)
            except Exception as e:
                flash(f"Error processing webcam image: {e}", "danger")
                return redirect(url_for('admin.dashboard'))
        else:
             flash('Please upload a photo or use the webcam!', 'warning')
             return redirect(url_for('admin.dashboard'))

        # 3. Generate Encodings
        encodings = face_recognition.face_encodings(image)

        if len(encodings) > 0:
            # 4. Save User
            new_user = User(name=name, position=position)
            db.session.add(new_user)
            db.session.commit()

            # 5. Save Encoding (The "FaceID")
            new_encoding = Encoding(user_id=new_user.id, encoding_data=encodings[0])
            db.session.add(new_encoding)
            db.session.commit()
            
            # 6. Reload cache so the new user is recognized instantly
            from app.routes.attendance import reload_face_cache
            reload_face_cache()

            flash(f'Staff Member {name} enrolled successfully!', 'success')
        else:
            flash('No face detected in the photo. Please try again.', 'warning')
    except Exception as e:
        flash(f'Error processing photo: {str(e)}', 'danger')

    return redirect(url_for('admin.dashboard'))

@admin_bp.route('/admin/download_report')
def download_report():
    # 1. Query all attendance records
    # We join with User table to get names, not just IDs
    records = db.session.query(Attendance, User).join(User, Attendance.user_id == User.id).all()

    # 2. Create CSV Data
    csv_data = "Staff ID,Name,Date,Time,Status\n"
    for attendance, user in records:
        csv_data += f"{user.id},{user.name},{attendance.date},{attendance.timestamp.strftime('%H:%M:%S')},{attendance.status}\n"

    # 3. Return as a downloadable file
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=attendance_report.csv"}
    )

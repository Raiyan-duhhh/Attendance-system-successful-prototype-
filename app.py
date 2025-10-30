import os
import cv2
import numpy as np
import face_recognition
import base64
import csv
from io import StringIO
from datetime import datetime, date, time
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, Response, abort, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import pandas as pd

# --- APP CONFIGURATION ---

basedir = os.path.abspath(os.path.dirname(__file__))
instance_path = os.path.join(basedir, 'instance')
upload_folder = os.path.join(basedir, 'uploads')

os.makedirs(instance_path, exist_ok=True)
os.makedirs(upload_folder, exist_ok=True)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your_very_secret_key_change_this_in_production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(instance_path, 'site.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = upload_folder
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size

# --- DATABASE & EXTENSIONS SETUP ---

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'staff_login'
login_manager.login_message_category = 'info'

# --- DATABASE MODELS ---

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(20), unique=True, nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=True)
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(10), default='staff')  # 'admin' or 'staff'
    profile_picture = db.Column(db.String(500), nullable=True)
    is_first_login = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    encodings = db.relationship('FaceEncoding', backref='owner', lazy=True, cascade='all, delete-orphan')
    attendance = db.relationship('AttendanceRecord', backref='owner', lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class FaceEncoding(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    encoding = db.Column(db.PickleType, nullable=False)
    encoding_type = db.Column(db.String(20), default='primary')  # 'primary', 'variation_1', etc.
    confidence_score = db.Column(db.Float, default=1.0)
    match_count = db.Column(db.Integer, default=0)
    last_matched = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class AttendanceRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    check_in_time = db.Column(db.DateTime, nullable=True)
    check_out_time = db.Column(db.DateTime, nullable=True)
    attendance_type = db.Column(db.String(20), default='full_day')  # 'full_day', 'half_day', 'absent'
    check_in_status = db.Column(db.String(20), default='on_time')  # 'on_time', 'late', 'very_late'
    check_out_status = db.Column(db.String(20), default='on_time')  # 'on_time', 'early', 'late'
    confidence_score = db.Column(db.Float)
    notes = db.Column(db.String(200))  # Admin can add notes

class WorkingDays(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    total_days = db.Column(db.Integer, nullable=False, default=22)
    
    __table_args__ = (db.UniqueConstraint('month', 'year', name='_month_year_uc'),)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.context_processor
def inject_now():
    return {'now': datetime.now}

# --- HELPER FUNCTIONS ---

def decode_image(base64_string):
    """Decode a base64 string into an OpenCV image."""
    try:
        if "," in base64_string:
            base64_string = base64_string.split(',')[1]
        
        img_bytes = base64.b64decode(base64_string)
        img_np = np.frombuffer(img_bytes, dtype=np.uint8)
        img = cv2.imdecode(img_np, cv2.IMREAD_COLOR)
        return img
    except Exception as e:
        print(f"Error decoding image: {e}")
        return None

def get_face_encoding(image):
    """Get the face encoding from an image."""
    try:
        face_locations = face_recognition.face_locations(image)
        if not face_locations:
            return None
        
        face_encodings = face_recognition.face_encodings(image, face_locations)
        if not face_encodings:
            return None
            
        return face_encodings[0]
    except Exception as e:
        print(f"Error getting face encoding: {e}")
        return None

def get_attendance_status(current_time):
    """Determine attendance type based on time of day."""
    hour = current_time.hour
    minute = current_time.minute
    
    # Convert to time object for comparison
    ct = time(hour, minute)
    
    # Define time boundaries
    morning_start = time(9, 0)
    morning_cutoff = time(9, 30)
    lunch_start = time(13, 0)
    lunch_end = time(13, 40)
    afternoon_start = time(13, 40)
    evening_start = time(16, 10)
    evening_cutoff = time(16, 30)
    
    # Before 9:00 AM
    if ct < morning_start:
        return {'error': True, 'message': '⏰ Too early! Check-in starts at 9:00 AM'}
    
    # Morning check-in window (9:00 AM - 1:00 PM)
    elif ct >= morning_start and ct < lunch_start:
        if ct <= morning_cutoff:
            return {'type': 'check_in', 'status': 'on_time', 'message': 'Good morning! ✅ On time'}
        else:
            return {'type': 'check_in', 'status': 'late', 'message': 'Good morning! ⚠️ Late arrival'}
    
    # Lunch break (1:00 PM - 1:40 PM)
    elif ct >= lunch_start and ct < lunch_end:
        # Can check in (very late) or check out (half-day)
        return {'type': 'flexible', 'message': '🍽️ Lunch time - Check in (late) or Check out (half-day)'}
    
    # Afternoon session (1:40 PM - 4:10 PM)
    elif ct >= afternoon_start and ct < evening_start:
        return {'type': 'check_in_or_early_out', 'message': '📚 Afternoon session - Check in (very late) or Check out (early)'}
    
    # Evening check-out window (4:10 PM - 4:30 PM)
    elif ct >= evening_start and ct <= evening_cutoff:
        return {'type': 'check_out', 'status': 'on_time', 'message': 'Good evening! ✅ On time checkout'}
    
    # After 4:30 PM
    else:
        return {'type': 'check_out', 'status': 'late', 'message': 'Good evening! ⚠️ Late checkout'}

def recognize_face(unknown_encoding):
    """Match face against all stored encodings with Apple-style multi-encoding support."""
    all_encodings = FaceEncoding.query.all()
    if not all_encodings:
        return None, 0.0
    
    best_match = None
    best_distance = 1.0
    
    for enc in all_encodings:
        # Try strict matching first (0.4 tolerance)
        matches = face_recognition.compare_faces([enc.encoding], unknown_encoding, tolerance=0.4)
        if matches[0]:
            distance = face_recognition.face_distance([enc.encoding], unknown_encoding)[0]
            if distance < best_distance:
                best_distance = distance
                best_match = enc
        else:
            # Try flexible matching (0.6 tolerance)
            matches = face_recognition.compare_faces([enc.encoding], unknown_encoding, tolerance=0.6)
            if matches[0]:
                distance = face_recognition.face_distance([enc.encoding], unknown_encoding)[0]
                if distance < best_distance:
                    best_distance = distance
                    best_match = enc
    
    if best_match:
        # Update match statistics
        best_match.match_count += 1
        best_match.last_matched = datetime.now()
        
        # Learn new variation if confidence is high
        confidence = 1.0 - best_distance
        if confidence > 0.95:
            # Check if we should store this as a new variation
            user_encodings = FaceEncoding.query.filter_by(user_id=best_match.user_id).count()
            if user_encodings < 5:  # Max 5 encodings per user
                new_encoding = FaceEncoding(
                    user_id=best_match.user_id,
                    encoding=unknown_encoding,
                    encoding_type=f'variation_{user_encodings}',
                    confidence_score=confidence
                )
                db.session.add(new_encoding)
        
        db.session.commit()
        return best_match.user_id, confidence
    
    return None, 0.0

def calculate_attendance_percentage(user_id, month=None, year=None):
    """Calculate attendance percentage for a user."""
    if month is None:
        month = datetime.now().month
    if year is None:
        year = datetime.now().year
    
    working_days_record = WorkingDays.query.filter_by(month=month, year=year).first()
    if not working_days_record:
        working_days_record = WorkingDays(month=month, year=year, total_days=22)
        db.session.add(working_days_record)
        db.session.commit()
    
    total_working_days = working_days_record.total_days
    
    records = AttendanceRecord.query.filter(
        AttendanceRecord.user_id == user_id,
        db.extract('month', AttendanceRecord.date) == month,
        db.extract('year', AttendanceRecord.date) == year
    ).all()
    
    # Calculate days present (accounting for half-days)
    days_present = 0.0
    for record in records:
        if record.attendance_type == 'full_day':
            days_present += 1.0
        elif record.attendance_type == 'half_day':
            days_present += 0.5
    
    percentage = (days_present / total_working_days * 100) if total_working_days > 0 else 0
    
    return {
        'days_present': days_present,
        'total_working_days': total_working_days,
        'percentage': round(percentage, 2),
        'records': records
    }

# --- PUBLIC ROUTES ---

@app.route('/')
def index():
    """Public landing page - Camera and Mark Attendance button only."""
    return render_template('index.html')

@app.route('/mark_attendance', methods=['POST'])
def mark_attendance():
    """Public endpoint - mark attendance via face recognition."""
    try:
        data = request.get_json()
        image_data = data['image']
        
        image = decode_image(image_data)
        if image is None:
            return jsonify({'status': 'error', 'message': '❌ Invalid image data'})
            
        unknown_encoding = get_face_encoding(image)
        if unknown_encoding is None:
            return jsonify({'status': 'error', 'message': '❌ No face detected. Please position your face clearly.'})

        # Recognize face
        user_id, confidence = recognize_face(unknown_encoding)
        
        if user_id is None:
            return jsonify({'status': 'error', 'message': '❌ Face not recognized. Please contact admin.'})
        
        user = User.query.get(user_id)
        current_time = datetime.now()
        today = date.today()
        
        # Get attendance status based on time
        time_status = get_attendance_status(current_time)
        
        if time_status.get('error'):
            return jsonify({'status': 'error', 'message': time_status['message']})
        
        # Get or create today's record
        record = AttendanceRecord.query.filter_by(user_id=user_id, date=today).first()
        
        # Handle check-in
        if time_status['type'] in ['check_in', 'flexible', 'check_in_or_early_out']:
            if record and record.check_in_time:
                return jsonify({
                    'status': 'info',
                    'message': f'Welcome {user.full_name}! You already checked in at {record.check_in_time.strftime("%I:%M %p")}.',
                    'user': user.full_name,
                    'profile_pic': user.profile_picture
                })
            
            if not record:
                record = AttendanceRecord(user_id=user_id, date=today)
            
            record.check_in_time = current_time
            record.check_in_status = time_status.get('status', 'very_late')
            record.confidence_score = confidence
            
            # Determine attendance type
            if current_time.time() > time(13, 0):  # After 1 PM
                record.attendance_type = 'half_day'
            else:
                record.attendance_type = 'full_day'
            
            db.session.add(record)
            db.session.commit()
            
            return jsonify({
                'status': 'success',
                'message': f'{time_status["message"]}, {user.full_name}!',
                'user': user.full_name,
                'profile_pic': user.profile_picture,
                'time': current_time.strftime("%I:%M %p"),
                'confidence': round(confidence * 100, 1)
            })
        
        # Handle check-out
        elif time_status['type'] in ['check_out', 'flexible', 'check_in_or_early_out']:
            if not record or not record.check_in_time:
                return jsonify({
                    'status': 'error',
                    'message': f'{user.full_name}, you need to check in first!'
                })
            
            if record.check_out_time:
                return jsonify({
                    'status': 'info',
                    'message': f'{user.full_name}, you already checked out at {record.check_out_time.strftime("%I:%M %p")}.',
                    'user': user.full_name,
                    'profile_pic': user.profile_picture
                })
            
            record.check_out_time = current_time
            
            # Determine checkout status
            if current_time.time() < time(13, 40):  # Before afternoon session
                record.check_out_status = 'early'
                record.attendance_type = 'half_day'
            elif current_time.time() > time(16, 30):  # After 4:30 PM
                record.check_out_status = 'late'
            else:
                record.check_out_status = 'on_time'
            
            db.session.commit()
            
            return jsonify({
                'status': 'success',
                'message': f'{time_status["message"]}, {user.full_name}!',
                'user': user.full_name,
                'profile_pic': user.profile_picture,
                'time': current_time.strftime("%I:%M %p"),
                'type': record.attendance_type
            })

    except Exception as e:
        return jsonify({'status': 'error', 'message': f'❌ Error: {str(e)}'})

# --- STAFF ROUTES ---

@app.route('/staff/login', methods=['GET', 'POST'])
def staff_login():
    """Staff login page."""
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('staff_dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            if user.role == 'admin':
                flash('Please use admin login.', 'warning')
                return redirect(url_for('admin_login'))
            
            login_user(user, remember=True)
            
            # Check if first login (needs face setup)
            if user.is_first_login:
                return redirect(url_for('first_login_setup'))
            
            flash('Logged in successfully!', 'success')
            return redirect(url_for('staff_dashboard'))
        else:
            flash('Invalid username or password', 'danger')
            
    return render_template('staff_login.html')

@app.route('/staff/dashboard')
@login_required
def staff_dashboard():
    """Staff dashboard - personal attendance view."""
    if current_user.role == 'admin':
        return redirect(url_for('admin_dashboard'))
    
    # Personal stats
    personal_stats = calculate_attendance_percentage(current_user.id)
    
    # Today's overall stats (for all staff)
    today = date.today()
    total_staff = User.query.filter_by(role='staff').count()
    checked_in_today = AttendanceRecord.query.filter_by(date=today).filter(
        AttendanceRecord.check_in_time.isnot(None)
    ).count()
    
    overall_today = {
        'total': total_staff,
        'checked_in': checked_in_today,
        'percentage': round((checked_in_today / total_staff * 100), 1) if total_staff > 0 else 0
    }
    
    return render_template('staff_dashboard.html',
                         personal_stats=personal_stats,
                         overall_today=overall_today,
                         current_month=datetime.now().strftime('%B %Y'))

@app.route('/staff/first-login-setup', methods=['GET', 'POST'])
@login_required
def first_login_setup():
    """First login - capture face encodings (multi-angle)."""
    if not current_user.is_first_login:
        return redirect(url_for('staff_dashboard'))
    
    if request.method == 'POST':
        try:
            # Get all captured face images
            face_images = request.form.getlist('face_images[]')
            
            if len(face_images) < 3:
                flash('Please capture at least 3 face images', 'danger')
                return redirect(url_for('first_login_setup'))
            
            encodings_saved = 0
            for idx, img_data in enumerate(face_images):
                image = decode_image(img_data)
                encoding = get_face_encoding(image)
                
                if encoding is not None:
                    enc_type = 'primary' if idx == 0 else f'variation_{idx}'
                    new_encoding = FaceEncoding(
                        user_id=current_user.id,
                        encoding=encoding,
                        encoding_type=enc_type,
                        confidence_score=1.0
                    )
                    db.session.add(new_encoding)
                    encodings_saved += 1
            
            if encodings_saved > 0:
                current_user.is_first_login = False
                db.session.commit()
                flash(f'✅ Face ID setup complete! {encodings_saved} encodings saved.', 'success')
                return redirect(url_for('staff_dashboard'))
            else:
                flash('❌ No face detected. Please try again.', 'danger')
                
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
    
    return render_template('first_login_setup.html')

@app.route('/staff/logout')
@login_required
def staff_logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

# --- ADMIN ROUTES ---

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    """Admin login page."""
    if current_user.is_authenticated:
        if current_user.role == 'staff':
            return redirect(url_for('staff_dashboard'))
        return redirect(url_for('admin_dashboard'))
    
    # Check if any admin exists
    admin_exists = User.query.filter_by(role='admin').first() is not None
    
    if not admin_exists:
        flash('No admin account exists. Please register the first admin.', 'info')
        return redirect(url_for('admin_register_first'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username, role='admin').first()
        
        if user and user.check_password(password):
            login_user(user, remember=True)
            flash('Admin logged in successfully!', 'success')
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid admin credentials', 'danger')
            
    return render_template('admin_login.html')

@app.route('/admin/register-first', methods=['GET', 'POST'])
def admin_register_first():
    """First-time admin registration (HoD)."""
    # Check if admin already exists
    if User.query.filter_by(role='admin').first():
        flash('Admin already exists. Please login.', 'info')
        return redirect(url_for('admin_login'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        full_name = request.form.get('full_name')
        email = request.form.get('email')
        password = request.form.get('password')
        face_image_data = request.form.get('face_image_data')
        
        if not face_image_data:
            flash('Please capture your face', 'danger')
            return redirect(url_for('admin_register_first'))
        
        try:
            # Check if username exists
            existing = User.query.filter_by(username=username).first()
            if existing:
                flash('Username already exists', 'danger')
                return redirect(url_for('admin_register_first'))
            
            # Create admin user
            admin = User(
                username=username,
                full_name=full_name,
                email=email,
                role='admin',
                profile_picture=face_image_data,
                is_first_login=False
            )
            admin.set_password(password)
            db.session.add(admin)
            db.session.commit()
            
            # Save face encoding
            image = decode_image(face_image_data)
            encoding = get_face_encoding(image)
            
            if encoding:
                face_enc = FaceEncoding(
                    user_id=admin.id,
                    encoding=encoding,
                    encoding_type='primary'
                )
                db.session.add(face_enc)
                db.session.commit()
            
            flash('✅ Admin account created successfully! You can now login.', 'success')
            return redirect(url_for('admin_login'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    
    return render_template('admin_register_first.html')

@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    """Admin dashboard - view all staff."""
    if current_user.role != 'admin':
        abort(403)
    
    # Get all staff
    staff_list = User.query.filter_by(role='staff').all()
    staff_stats = []
    
    for staff in staff_list:
        stats = calculate_attendance_percentage(staff.id)
        stats['user'] = staff
        staff_stats.append(stats)
    
    # Today's summary
    today = date.today()
    total_staff = len(staff_list)
    checked_in = AttendanceRecord.query.filter_by(date=today).filter(
        AttendanceRecord.check_in_time.isnot(None)
    ).count()
    late_today = AttendanceRecord.query.filter_by(date=today, check_in_status='late').count()
    
    today_summary = {
        'total': total_staff,
        'checked_in': checked_in,
        'late': late_today,
        'absent': total_staff - checked_in
    }
    
    return render_template('admin_dashboard.html',
                         staff_stats=staff_stats,
                         today_summary=today_summary,
                         current_month=datetime.now().strftime('%B %Y'))

@app.route('/admin/register-staff', methods=['GET', 'POST'])
@login_required
def admin_register_staff():
    """Admin registers new staff (manual)."""
    if current_user.role != 'admin':
        abort(403)
    
    if request.method == 'POST':
        username = request.form.get('username')
        full_name = request.form.get('full_name')
        email = request.form.get('email')
        temp_password = request.form.get('password', 'Welcome@2025')
        
        try:
            existing = User.query.filter_by(username=username).first()
            if existing:
                flash('Username already exists', 'danger')
                return redirect(url_for('admin_register_staff'))
            
            new_staff = User(
                username=username,
                full_name=full_name,
                email=email,
                role='staff',
                is_first_login=True
            )
            new_staff.set_password(temp_password)
            db.session.add(new_staff)
            db.session.commit()
            
            flash(f'✅ Staff {full_name} registered! Temp password: {temp_password}', 'success')
            return redirect(url_for('admin_dashboard'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    
    return render_template('admin_register_staff.html')

@app.route('/admin/bulk-register', methods=['GET', 'POST'])
@login_required
def admin_bulk_register():
    """Admin bulk uploads staff via Excel."""
    if current_user.role != 'admin':
        abort(403)
    
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file uploaded', 'danger')
            return redirect(url_for('admin_bulk_register'))
        
        file = request.files['file']
        if file.filename == '':
            flash('No file selected', 'danger')
            return redirect(url_for('admin_bulk_register'))
        
        if file and file.filename.endswith(('.xlsx', '.xls', '.csv')):
            try:
                # Read Excel/CSV
                if file.filename.endswith('.csv'):
                    df = pd.read_csv(file)
                else:
                    df = pd.read_excel(file)
                
                required_cols = ['Full Name', 'Username', 'Email']
                if not all(col in df.columns for col in required_cols):
                    flash(f'Excel must have columns: {", ".join(required_cols)}', 'danger')
                    return redirect(url_for('admin_bulk_register'))
                
                created = 0
                errors = []
                
                for _, row in df.iterrows():
                    username = str(row['Username']).strip()
                    full_name = str(row['Full Name']).strip()
                    email = str(row['Email']).strip()
                    
                    # Check if exists
                    if User.query.filter_by(username=username).first():
                        errors.append(f'{username} already exists')
                        continue
                    
                    temp_password = 'Welcome@2025'
                    new_staff = User(
                        username=username,
                        full_name=full_name,
                        email=email,
                        role='staff',
                        is_first_login=True
                    )
                    new_staff.set_password(temp_password)
                    db.session.add(new_staff)
                    created += 1
                
                db.session.commit()
                
                flash(f'✅ {created} staff members created! Default password: Welcome@2025', 'success')
                if errors:
                    flash(f'⚠️ Errors: {", ".join(errors[:5])}...', 'warning')
                
                return redirect(url_for('admin_dashboard'))
                
            except Exception as e:
                db.session.rollback()
                flash(f'Error processing file: {str(e)}', 'danger')
        else:
            flash('Invalid file format. Use .xlsx, .xls, or .csv', 'danger')
    
    return render_template('admin_bulk_register.html')

@app.route('/admin/working-days', methods=['GET', 'POST'])
@login_required
def manage_working_days():
    """Admin sets working days for each month."""
    if current_user.role != 'admin':
        abort(403)
    
    if request.method == 'POST':
        month = int(request.form.get('month'))
        year = int(request.form.get('year'))
        total_days = int(request.form.get('total_days'))
        
        record = WorkingDays.query.filter_by(month=month, year=year).first()
        if record:
            record.total_days = total_days
        else:
            record = WorkingDays(month=month, year=year, total_days=total_days)
            db.session.add(record)
        
        db.session.commit()
        flash(f'✅ Working days updated for {month}/{year}: {total_days} days', 'success')
        return redirect(url_for('manage_working_days'))
    
    records = WorkingDays.query.order_by(WorkingDays.year.desc(), WorkingDays.month.desc()).all()
    return render_template('manage_working_days.html', records=records)

@app.route('/admin/export-csv')
@login_required
def export_csv():
    """Export all attendance data to CSV."""
    if current_user.role != 'admin':
        abort(403)
    
    output = StringIO()
    writer = csv.writer(output)
    
    writer.writerow(['Date', 'Username', 'Full Name', 'Check In', 'Check Out', 
                    'Type', 'Check-in Status', 'Check-out Status', 'Confidence'])
    
    records = AttendanceRecord.query.join(User).order_by(AttendanceRecord.date.desc()).all()
    for record in records:
        writer.writerow([
            record.date.strftime('%Y-%m-%d'),
            record.owner.username,
            record.owner.full_name,
            record.check_in_time.strftime('%H:%M:%S') if record.check_in_time else '',
            record.check_out_time.strftime('%H:%M:%S') if record.check_out_time else '',
            record.attendance_type,
            record.check_in_status,
            record.check_out_status,
            f'{record.confidence_score * 100:.1f}%' if record.confidence_score else ''
        ])
    
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment;filename=attendance_{datetime.now().strftime("%Y%m%d")}.csv'}
    )

@app.route('/admin/logout')
@login_required
def admin_logout():
    logout_user()
    flash('Admin logged out', 'info')
    return redirect(url_for('index'))

# --- MAIN EXECUTION ---

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
import face_recognition
import numpy as np
import csv
import io
import base64
import cv2
import calendar
from datetime import date, datetime, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, Response
from flask_login import login_required, current_user, login_user, logout_user
from sqlalchemy import func, desc, extract
from app import db
from app.models.user import User, Encoding, Attendance, Admin, Settings, Holiday

admin_bp = Blueprint('admin', __name__)


@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('admin.dashboard'))
    
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        admin = Admin.query.filter_by(username=username).first()
        
        if admin and admin.check_password(password):
            login_user(admin)
            next_page = request.args.get('next')
            return redirect(next_page or url_for('admin.dashboard'))
        else:
            flash('Invalid username or password', 'danger')
            
    return render_template('admin_login.html')

@admin_bp.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('admin.login'))

@admin_bp.route('/admin')
@login_required
def dashboard():
    users = User.query.all()
    total_users = len(users)
    today = date.today()

    # 1. Today's Attendance (Unique Users)
    today_attendance_query = db.session.query(Attendance).filter(Attendance.date == today)
    present_records = today_attendance_query.all()
    present_user_ids = {r.user_id for r in present_records}
    
    today_present = len(present_user_ids)
    today_absent = total_users - today_present

    # Calculate On Time vs Late (distinct users based on their FIRST entry of the day)
    # This logic assumes the earliest record determines status for the day
    late_count = 0
    on_time_count = 0
    
    # Simple check based on the records pulled
    # Note: If a user checks in multiple times, we should check their *first* status
    # For now, we count specific records or logic.
    # An easier way:
    on_time_count = db.session.query(func.count(func.distinct(Attendance.user_id))).filter(
        Attendance.date == today, 
        Attendance.status == 'On Time'
    ).scalar()
    
    late_count = db.session.query(func.count(func.distinct(Attendance.user_id))).filter(
        Attendance.date == today, 
        Attendance.status == 'Late'
    ).scalar()

    # 2. Recent Activity (Last 5 Global Check-ins)
    recent_activity = Attendance.query.order_by(Attendance.timestamp.desc()).limit(10).all()

    # 3. Weekly Trends (Last 7 Days)
    dates = []
    counts = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        dates.append(day.strftime("%a %d")) # Mon 12
        
        # Count unique users for that day
        day_count = db.session.query(Attendance.user_id).filter(Attendance.date == day).distinct().count()
        counts.append(day_count)

    return render_template('admin_dashboard.html', 
                           users=users, 
                           today_present=today_present,
                           today_absent=today_absent,
                           on_time_count=on_time_count,
                           late_count=late_count,
                           recent_activity=recent_activity,
                           chart_dates=dates,
                           chart_counts=counts,
                           present_user_ids=list(present_user_ids))

def process_admin_image(photo_file, photo_base64):
    """Detects source (file vs base64) and returns RGB image for face_recognition."""
    if photo_file and photo_file.filename != '':
        # Method 1: File Upload
        return face_recognition.load_image_file(photo_file)
    
    if photo_base64:
        # Method 2: Webcam Base64
        try:
            if ',' in photo_base64:
                _, encoded = photo_base64.split(',', 1)
            else:
                encoded = photo_base64
                
            image_bytes = base64.b64decode(encoded)
            nparr = np.frombuffer(image_bytes, np.uint8)
            img_cv2 = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            # Convert BGR (OpenCV) to RGB (face_recognition)
            return cv2.cvtColor(img_cv2, cv2.COLOR_BGR2RGB)
        except Exception as e:
            raise ValueError(f"Failed to decode webcam image: {str(e)}")

    raise ValueError("No image provided. Please upload a file or capture from webcam.")

@admin_bp.route('/admin/add-staff', methods=['POST'])
@login_required
def add_staff():
    # 1. Get Form Data
    name = request.form.get('name')
    position = request.form.get('position')
    photo_file = request.files.get('photo') # Uploaded file
    photo_base64 = request.form.get('photo_base64') # Captured from webcam

    if not name:
        flash('Name is required!', 'danger')
        return redirect(url_for('admin.dashboard'))

    # 2. Process & Save
    try:
        image = process_admin_image(photo_file, photo_base64)
        encodings = face_recognition.face_encodings(image)

        if len(encodings) > 0:
            # Save User
            new_user = User(name=name, position=position)
            db.session.add(new_user)
            db.session.commit()

            # Save Encoding
            new_encoding = Encoding(user_id=new_user.id, encoding_data=encodings[0])
            db.session.add(new_encoding)
            db.session.commit()
            
            # Reload cache
            from app.routes.attendance import reload_face_cache
            reload_face_cache()

            flash(f'Staff Member {name} enrolled successfully!', 'success')
        else:
            flash('No face detected. Please ensure the face is clearly visible.', 'warning')
            
    except ValueError as e:
        flash(str(e), 'warning')
    except Exception as e:
        flash(f'System Error: {str(e)}', 'danger')

    return redirect(url_for('admin.dashboard'))

@admin_bp.route('/admin/delete-staff/<int:user_id>', methods=['POST'])
@login_required
def delete_staff(user_id):
    user = User.query.get_or_404(user_id)
    try:
        # Delete user (Cascades to Encoding due to relationship, but let's be safe)
        db.session.delete(user)
        db.session.commit()
        
        # Reload cache to remove deleted face
        from app.routes.attendance import reload_face_cache
        reload_face_cache()
        
        flash(f'Staff member {user.name} removed successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting staff: {str(e)}', 'danger')
        
    return redirect(url_for('admin.dashboard'))

@admin_bp.route('/admin/reports')
@login_required
def reports():
    # 1. Get Filters (Default to Current Month)
    try:
        month = int(request.args.get('month', date.today().month))
        year = int(request.args.get('year', date.today().year))
    except ValueError:
        month = date.today().month
        year = date.today().year

    # 2. Calculate Stats (subtract holidays from working days)
    _, num_days = calendar.monthrange(year, month)
    # Count weekdays
    weekday_count = sum(1 for d in range(1, num_days+1) if date(year, month, d).weekday() < 5)
    # Subtract non-working holidays that fall on weekdays
    holidays_in_month = Holiday.query.filter(
        extract('month', Holiday.date) == month,
        extract('year', Holiday.date) == year,
        Holiday.is_working_day == False
    ).all()
    holiday_weekdays = sum(1 for h in holidays_in_month if h.date.weekday() < 5)
    working_days = weekday_count - holiday_weekdays
    
    users = User.query.all()
    report_data = []

    chart_distribution = {'Excellent': 0, 'Good': 0, 'Poor': 0}

    for user in users:
        # Count unique attendance days for this user in selected month
        days_present = db.session.query(func.count(func.distinct(Attendance.date))).filter(
            Attendance.user_id == user.id,
            extract('month', Attendance.date) == month,
            extract('year', Attendance.date) == year
        ).scalar()
        
        # Calculate Percentage
        percentage = (days_present / working_days * 100) if working_days > 0 else 0
        percentage = round(percentage, 1)

        # Categorize
        if percentage >= 80:
            status = 'Excellent'
            chart_distribution['Excellent'] += 1
        elif percentage >= 50:
            status = 'Good'
            chart_distribution['Good'] += 1
        else:
            status = 'Poor'
            chart_distribution['Poor'] += 1

        report_data.append({
            'user': user,
            'days_present': days_present,
            'working_days': working_days,
            'percentage': percentage,
            'status': status
        })

    template = 'partials/reports_partial.html' if request.args.get('partial') else 'admin_reports.html'
    return render_template(template, 
                           report_data=report_data, 
                           chart_data=chart_distribution,
                           selected_month=month, 
                           selected_year=year)

@admin_bp.route('/admin/download_report')
@login_required
def download_report():
    # 1. Get Filters
    try:
        month = int(request.args.get('month', date.today().month))
        year = int(request.args.get('year', date.today().year))
    except ValueError:
        month = date.today().month
        year = date.today().year

    # 2. Query Records for that Month
    records = db.session.query(Attendance, User).join(User, Attendance.user_id == User.id).filter(
        extract('month', Attendance.date) == month,
        extract('year', Attendance.date) == year
    ).order_by(Attendance.timestamp.desc()).all()

    # 3. Create CSV using csv.writer for proper escaping
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Staff ID', 'Name', 'Position', 'Date', 'Check In', 'Check Out', 'Check In Status', 'Check Out Status'])
    for attendance, user in records:
        check_out_str = attendance.check_out.strftime('%H:%M:%S') if attendance.check_out else ''
        co_status = attendance.check_out_status or ''
        writer.writerow([
            user.id,
            user.name,
            user.position,
            attendance.date,
            attendance.timestamp.strftime('%H:%M:%S'),
            check_out_str,
            attendance.status,
            co_status
        ])
    csv_data = output.getvalue()

    filename = f"attendance_report_{year}_{month:02d}.csv"
    
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename={filename}"}
    )

@admin_bp.route('/admin/settings', methods=['GET', 'POST'])
@login_required
def settings():
    setting_keys = ['college_start', 'grace_end', 'lunch_start', 'lunch_end', 'college_end', 'extended_end', 'min_checkout_gap']
    defaults = {
        'college_start': '09:30', 'grace_end': '09:45',
        'lunch_start': '13:00', 'lunch_end': '13:40',
        'college_end': '16:10', 'extended_end': '17:00',
        'min_checkout_gap': '30',
    }

    if request.method == 'POST':
        for key in setting_keys:
            value = request.form.get(key, defaults[key])
            setting = Settings.query.filter_by(key=key).first()
            if setting:
                setting.value = value
            else:
                db.session.add(Settings(key=key, value=value))
        db.session.commit()
        if request.form.get('partial'):
            return 'OK', 200
        flash('Settings saved successfully!', 'success')
        return redirect(url_for('admin.settings'))
    
    # GET — load current values
    current = {}
    for key in setting_keys:
        s = Settings.query.filter_by(key=key).first()
        current[key] = s.value if s else defaults[key]
    
    template = 'partials/settings_partial.html' if request.args.get('partial') else 'admin_settings.html'
    return render_template(template, settings=current)

@admin_bp.route('/admin/download_summary_report')
@login_required
def download_summary_report():
    """Export monthly summary CSV (name, days present, percentage, status)."""
    try:
        month = int(request.args.get('month', date.today().month))
        year = int(request.args.get('year', date.today().year))
    except ValueError:
        month = date.today().month
        year = date.today().year

    _, num_days = calendar.monthrange(year, month)
    weekday_count = sum(1 for d in range(1, num_days+1) if date(year, month, d).weekday() < 5)
    holidays_in_month = Holiday.query.filter(
        extract('month', Holiday.date) == month,
        extract('year', Holiday.date) == year,
        Holiday.is_working_day == False
    ).all()
    holiday_weekdays = sum(1 for h in holidays_in_month if h.date.weekday() < 5)
    working_days = weekday_count - holiday_weekdays

    users = User.query.all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Staff ID', 'Name', 'Position', 'Days Present', 'Working Days', 'Attendance %', 'Status'])
    
    for user in users:
        days_present = db.session.query(func.count(func.distinct(Attendance.date))).filter(
            Attendance.user_id == user.id,
            extract('month', Attendance.date) == month,
            extract('year', Attendance.date) == year
        ).scalar()
        percentage = round((days_present / working_days * 100), 1) if working_days > 0 else 0
        if percentage >= 80:
            status = 'Excellent'
        elif percentage >= 50:
            status = 'Good'
        else:
            status = 'Poor'
        writer.writerow([user.id, user.name, user.position, days_present, working_days, f'{percentage}%', status])

    filename = f"attendance_summary_{year}_{month:02d}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename={filename}"}
    )

@admin_bp.route('/admin/holidays', methods=['GET', 'POST'])
@login_required
def manage_holidays():
    if request.method == 'POST':
        date_str = request.form.get('date')
        reason = request.form.get('reason')
        holiday_type = request.form.get('holiday_type', 'holiday')
        is_working = request.form.get('is_working_day') == 'on'
        
        if date_str and reason:
            from datetime import datetime as dt
            holiday_date = dt.strptime(date_str, '%Y-%m-%d').date()
            # Check for duplicate
            existing = Holiday.query.filter_by(date=holiday_date).first()
            if existing:
                flash('A holiday already exists on this date.', 'warning')
            else:
                new_holiday = Holiday(
                    date=holiday_date,
                    reason=reason,
                    holiday_type=holiday_type,
                    is_working_day=is_working
                )
                db.session.add(new_holiday)
                db.session.commit()
                flash(f'Holiday "{reason}" added for {date_str}.', 'success')
        else:
            flash('Date and reason are required.', 'danger')
        return redirect(url_for('admin.manage_holidays'))
    
    holidays = Holiday.query.order_by(Holiday.date.desc()).all()
    return render_template('manage_holidays.html', holidays=holidays)

@admin_bp.route('/admin/holidays/delete/<int:holiday_id>', methods=['POST'])
@login_required
def delete_holiday(holiday_id):
    holiday = Holiday.query.get_or_404(holiday_id)
    db.session.delete(holiday)
    db.session.commit()
    flash(f'Holiday "{holiday.reason}" deleted.', 'success')
    return redirect(url_for('admin.manage_holidays'))


@admin_bp.route('/admin/manual-attendance', methods=['GET', 'POST'])
@login_required
def manual_attendance():
    users = User.query.order_by(User.name).all()

    if request.method == 'POST':
        user_id = request.form.get('user_id')
        date_str = request.form.get('date')        # YYYY-MM-DD
        time_str = request.form.get('time')         # HH:MM
        status = request.form.get('status', 'Present')

        # --- Validation ---
        if not all([user_id, date_str, time_str]):
            flash('All fields are required.', 'danger')
            return render_template('manual_attendance.html', users=users)

        user = User.query.get(int(user_id))
        if not user:
            flash('Selected user does not exist.', 'danger')
            return render_template('manual_attendance.html', users=users)

        try:
            record_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            record_time = datetime.strptime(time_str, '%H:%M').time()
            record_timestamp = datetime.combine(record_date, record_time)
        except ValueError:
            flash('Invalid date or time format.', 'danger')
            return render_template('manual_attendance.html', users=users)

        # --- Create Attendance Record ---
        new_record = Attendance(
            user_id=user.id,
            timestamp=record_timestamp,
            date=record_date,
            status=status
        )
        db.session.add(new_record)
        db.session.commit()

        flash(f'Attendance for {user.name} on {date_str} recorded successfully as "{status}".', 'success')
        return redirect(url_for('admin.dashboard'))

    return render_template('manual_attendance.html', users=users)


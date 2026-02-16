from datetime import datetime
from app import db, login
from sqlalchemy import PickleType
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

@login.user_loader
def load_user(id):
    return Admin.query.get(int(id))

class Admin(UserMixin, db.Model):
    __tablename__ = 'admin'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class User(db.Model):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    position = db.Column(db.String(100))
    pin_hash = db.Column(db.String(128), nullable=True)  # Optional staff PIN
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    encodings = db.relationship('Encoding', backref='user', lazy=True, cascade="all, delete-orphan")
    attendance_records = db.relationship('Attendance', backref='user', lazy=True, cascade="all, delete-orphan")

    def set_pin(self, pin):
        """Set a numeric PIN for staff login."""
        self.pin_hash = generate_password_hash(str(pin))

    def check_pin(self, pin):
        """Verify the staff PIN."""
        if not self.pin_hash:
            return True  # No PIN set = allow access (backward compatible)
        return check_password_hash(self.pin_hash, str(pin))

class Encoding(db.Model):
    __tablename__ = 'encoding'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    encoding_data = db.Column(PickleType, nullable=False)  # Stores the numpy array
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Attendance(db.Model):
    __tablename__ = 'attendance'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    check_out = db.Column(db.DateTime, nullable=True)  # NULL until they check out
    check_out_status = db.Column(db.String(20), nullable=True)  # 'Left Early', 'On Time', 'Extended'
    date = db.Column(db.Date, default=datetime.utcnow, nullable=False)
    status = db.Column(db.String(20)) # 'On Time', 'Late'

class Settings(db.Model):
    __tablename__ = 'settings'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(50), unique=True, nullable=False)
    value = db.Column(db.String(200), nullable=False)

class Holiday(db.Model):
    __tablename__ = 'holiday'
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, unique=True)
    reason = db.Column(db.String(200), nullable=False)
    holiday_type = db.Column(db.String(20), nullable=False, default='holiday')  # 'holiday', 'exam_day', 'special'
    is_working_day = db.Column(db.Boolean, default=False)  # If True, staff CAN mark attendance
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


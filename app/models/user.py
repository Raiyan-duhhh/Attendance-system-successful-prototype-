from datetime import datetime
from app import db
from sqlalchemy import PickleType

class User(db.Model):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    position = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    encodings = db.relationship('Encoding', backref='user', lazy=True, cascade="all, delete-orphan")
    attendance_records = db.relationship('Attendance', backref='user', lazy=True)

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
    date = db.Column(db.Date, default=datetime.utcnow, nullable=False)
    status = db.Column(db.String(20)) # 'On Time', 'Late'

import datetime
from flask_sqlalchemy import SQLAlchemy

# Initialize SQLAlchemy instance.
# app.py will import 'db' and bind it using db.init_app(app).
db = SQLAlchemy()


class User(db.Model):
    """
    User Model:
    Represents the 'users' table in our database for authentication.
    """
    __tablename__ = "users"

    # Primary key: Unique identifier for each user
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # Unique username for login
    username = db.Column(db.String(50), unique=True, nullable=False)

    # Password
    password = db.Column(db.String(255), nullable=False)

    def __repr__(self):
        return f"<User id={self.id} username='{self.username}'>"


class JobApplication(db.Model):
    """
    JobApplication Model:
    Represents the 'job_applications' table in our database.
    Each application is linked to a specific user via 'user_id'.
    """
    __tablename__ = "job_applications"

    # Primary key: Unique identifier for each application
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # Foreign Key: Connects this job application to the User who created it (nullable for backward compatibility)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    # Name of the company
    company = db.Column(db.String(120), nullable=False)

    # Job title or internship role applied for
    role = db.Column(db.String(120), nullable=False)

    # Date when the application was submitted
    applied_date = db.Column(db.Date, default=datetime.date.today, nullable=False)

    # Status of the application
    status = db.Column(db.String(50), default="Applied", nullable=False)

    # Link to the job posting (Optional)
    job_link = db.Column(db.String(255), nullable=True)

    # Timestamp when this record was added
    created_at = db.Column(db.DateTime, default=datetime.datetime.now, nullable=False)

    def to_dict(self):
        """Helper method to serialize the model into a dictionary for JSON responses."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "company": self.company,
            "role": self.role,
            "applied_date": self.applied_date.strftime("%Y-%m-%d") if self.applied_date else None,
            "status": self.status,
            "job_link": self.job_link,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None
        }

    def __repr__(self):
        return f"<JobApplication id={self.id} user_id={self.user_id} company='{self.company}' role='{self.role}' status='{self.status}'>"

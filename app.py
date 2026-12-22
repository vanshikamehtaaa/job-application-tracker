import os
import datetime
from flask import Flask, request, jsonify, render_template, redirect, url_for, flash, session, send_from_directory
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func, or_
from models import db, JobApplication, User
from match_engine import extract_text_from_pdf, analyze_resume_match

app = Flask(__name__)

# Secret key required for Flask session & flash alert messages
app.secret_key = os.getenv("SECRET_KEY", "job-tracker-secret-key-2026")

# Upload folder for candidate resumes
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# Allowed application statuses for validation
ALLOWED_STATUSES = ["Applied", "Interviewing", "Offered", "Rejected"]

DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "mysqlpass")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_NAME = os.getenv("DB_NAME", "job_tracker_db")

# SQLAlchemy MySQL connection string format:
# mysql+pymysql://<username>:<password>@<host>:<port>/<database_name>
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
    "DATABASE_URL",
    f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# Disable SQLAlchemy event modification tracking to save memory and improve performance
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Bind the SQLAlchemy db instance from models.py to this Flask application
db.init_app(app)

# Automatically create database tables when the application starts (if they do not already exist)
with app.app_context():
    db.create_all()

    # Auto-migration: Ensure user_id column exists in existing MySQL job_applications table
    try:
        from sqlalchemy import text
        with db.engine.connect() as conn:
            res = conn.execute(text("SHOW COLUMNS FROM job_applications LIKE 'user_id'")).fetchall()
            if not res:
                conn.execute(text("ALTER TABLE job_applications ADD COLUMN user_id INT NULL"))
                conn.commit()
    except Exception as e:
        print(f"Auto-migration note: {e}")


# ==============================================================================
# AUTHENTICATION ROUTES (REGISTER / LOGIN)
# ==============================================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    if request.is_json:
        data = request.get_json() or {}
        username = data.get("username", "").strip()
        password = data.get("password", "").strip()
    else:
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

    if not username or not password:
        if request.is_json:
            return jsonify({"error": "Both username and password are required!"}), 400
        flash("Both username and password are required!", "error")
        return redirect(url_for("register"))

    # Check: Username pehle se toh nahi hai? (Case-insensitive check)
    existing_user = User.query.filter(func.lower(User.username) == func.lower(username)).first()
    if existing_user:
        if request.is_json:
            return jsonify({"error": "Username already exists!"}), 409
        flash("Username already exists! Please choose another or login.", "error")
        return redirect(url_for("register"))

    # Naya user create aur save karo with hashed password
    new_user = User(username=username, password=generate_password_hash(password))
    db.session.add(new_user)
    db.session.commit()

    if request.is_json:
        return jsonify({"message": "User registered successfully!"}), 201

    flash("Account created successfully! Please login.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    if request.is_json:
        data = request.get_json() or {}
        username = data.get("username", "").strip()
        password = data.get("password", "").strip()
    else:
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

    if not username or not password:
        if request.is_json:
            return jsonify({"error": "Both username and password are required!"}), 400
        flash("Both username and password are required!", "error")
        return redirect(url_for("login"))

    # 1. Database me user dhoondo (Case-insensitive)
    user = User.query.filter(func.lower(User.username) == func.lower(username)).first()

    # 2. Verify hashed password
    if not user or not check_password_hash(user.password, password):
        if request.is_json:
            return jsonify({"error": "Invalid username or password!"}), 401
        flash("Invalid username or password!", "error")
        return redirect(url_for("login"))

    # 3. Login successful! Session me ID store kar lo
    session["user_id"] = user.id
    session["username"] = user.username

    if request.is_json:
        return jsonify({
            "message": f"Welcome back, {user.username}!",
            "user_id": user.id
        }), 200

    flash(f"Welcome back, {user.username}!", "success")
    return redirect(url_for("dashboard"))


@app.route("/logout", methods=["GET", "POST"])
def logout():
    session.pop("user_id", None)
    session.pop("username", None)
    if request.is_json:
        return jsonify({"message": "Logged out successfully!"}), 200
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ==============================================================================
# 2. WEB UI ROUTES (HTML / JINJA2 TEMPLATES - NO JAVASCRIPT)
# ==============================================================================

# Route: GET /
@app.route("/", methods=["GET"])
def dashboard():
    current_user_id = session.get("user_id")

    # If user is logged in, fetch their applications, else fetch all
    if current_user_id:
        applications = (
            JobApplication.query.filter_by(user_id=current_user_id)
            .order_by(JobApplication.applied_date.desc())
            .all()
        )
    else:
        applications = JobApplication.query.order_by(JobApplication.applied_date.desc()).all()

    today_str = datetime.date.today().strftime("%Y-%m-%d")
    return render_template(
        "dashboard.html",
        applications=applications,
        today=today_str,
        current_user=session.get("username")
    )


# Route: POST /applications/add (Web UI form submission)
@app.route("/applications/add", methods=["POST"])
def add_application_form():
    company = request.form.get("company", "").strip()
    role = request.form.get("role", "").strip()

    if not company or not role:
        flash("Both Company and Role are required fields!", "error")
        return redirect(url_for("dashboard"))

    # Parse applied_date from HTML date input (format: YYYY-MM-DD)
    applied_date_str = request.form.get("applied_date")
    if applied_date_str:
        try:
            applied_date = datetime.datetime.strptime(applied_date_str, "%Y-%m-%d").date()
        except ValueError:
            applied_date = datetime.date.today()
    else:
        applied_date = datetime.date.today()

    status = request.form.get("status", "Applied").strip()
    if status not in ALLOWED_STATUSES:
        status = "Applied"

    job_link = request.form.get("job_link", "").strip() or None
    current_user_id = session.get("user_id")

    new_app = JobApplication(
        user_id=current_user_id,
        company=company,
        role=role,
        applied_date=applied_date,
        status=status,
        job_link=job_link
    )

    try:
        db.session.add(new_app)
        db.session.commit()
        flash(f"Application for '{company} ({role})' saved to tracker!", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Failed to add application: {str(e)}", "error")

    return redirect(url_for("dashboard"))



@app.route("/analyze", methods=["POST"])
@app.route("/match", methods=["POST"])
def analyze_instant():
    """
    Direct in-memory AI Resume & JD evaluation.
    Processes uploaded PDF in RAM without saving to disk.
    Does NOT save to database. Returns direct answers immediately.
    """
    job_description = request.form.get("job_description", "").strip()
    resume_text = request.form.get("resume_text", "").strip()
    resume_file = request.files.get("resume_file")

    # In-memory stream extraction - NEVER saved to disk
    if resume_file and resume_file.filename and resume_file.filename.lower().endswith(".pdf"):
        try:
            extracted = extract_text_from_pdf(resume_file)
            if extracted:
                resume_text = extracted
        except Exception as e:
            print(f"Error reading PDF in-memory: {e}")

    # Fallback if PDF has minimal text or raw file name
    if not resume_text and resume_file and resume_file.filename:
        resume_text = f"Candidate submitted resume file {resume_file.filename}."

    if not resume_text or not job_description:
        flash("Please provide both Resume (PDF upload or pasted text) and Job Description!", "error")
        return redirect(url_for("dashboard"))

    # Direct in-memory AI review - NEVER saved to database
    try:
        instant_result = analyze_resume_match(resume_text, job_description)
    except Exception as e:
        instant_result = {
            "match_score": 60,
            "role_identified": "Target Role",
            "matched_skills": [],
            "missing_skills": [],
            "hr_verdict": f"Notice: Analysis encountered an issue ({str(e)[:60]}).",
            "suggestions": "Please re-verify your inputs and try again."
        }

    current_user_id = session.get("user_id")
    if current_user_id:
        applications = (
            JobApplication.query.filter_by(user_id=current_user_id)
            .order_by(JobApplication.applied_date.desc())
            .all()
        )
    else:
        applications = []

    today_str = datetime.date.today().strftime("%Y-%m-%d")
    return render_template(
        "dashboard.html",
        applications=applications,
        today=today_str,
        current_user=session.get("username"),
        instant_result=instant_result,
        entered_jd=job_description
    )


# Route: POST /api/analyze & POST /api/match (Stateless API - ZERO DB / DISK STORAGE)
@app.route("/api/analyze", methods=["POST"])
@app.route("/api/match", methods=["POST"])
def api_analyze_instant():
    """
    Stateless REST API for Instant AI Resume Matching.
    Accepts JSON or multipart/form-data.
    Zero database save. Zero file save. Returns direct answer.
    """
    resume_text = ""
    job_description = ""

    if request.is_json:
        data = request.get_json() or {}
        resume_text = data.get("resume_text", "").strip()
        job_description = data.get("job_description", "").strip()
    else:
        job_description = request.form.get("job_description", "").strip()
        resume_text = request.form.get("resume_text", "").strip()
        resume_file = request.files.get("resume_file")
        if resume_file and resume_file.filename and resume_file.filename.lower().endswith(".pdf"):
            extracted = extract_text_from_pdf(resume_file.stream)
            if extracted:
                resume_text = extracted

    if not resume_text or not job_description:
        return jsonify({
            "error": "Both 'resume_text' (or 'resume_file' PDF) and 'job_description' are required."
        }), 400

    # In-memory execution without any DB or disk storage
    result = analyze_resume_match(resume_text, job_description)

    return jsonify({
        "success": True,
        "data": result
    }), 200


# Route: POST /applications/delete/<id> (Web UI form delete button)
@app.route("/applications/delete/<int:id>", methods=["POST"])
def delete_application_form(id):
    application = db.session.get(JobApplication, id)
    if not application:
        flash(f"Application #{id} not found.", "error")
        return redirect(url_for("dashboard"))

    try:
        db.session.delete(application)
        db.session.commit()
        flash(f"Application #{id} for '{application.company}' deleted successfully.", "info")
    except Exception as e:
        db.session.rollback()
        flash(f"Failed to delete application: {str(e)}", "error")

    return redirect(url_for("dashboard"))


# ==============================================================================
# 3. REST API ENDPOINTS
# ==============================================================================

# ------------------------------------------------------------------------------
# ------------------------------------------------------------------------------
@app.route("/api/applications", methods=["GET"])
def get_applications():
    # Query all job application records from MySQL
    applications = JobApplication.query.order_by(JobApplication.applied_date.desc()).all()

    # Convert each SQLAlchemy model instance into a Python dictionary using to_dict()
    # yha array of dict banegi   
    applications_data = [app_record.to_dict() for app_record in applications]

    # Return the list as a JSON response with status code 200 (OK)
    return jsonify(applications_data), 200


# ------------------------------------------------------------------------------
# Endpoint 2: POST /api/applications
# Description:
#   Creates a new job or internship application record in the database.
# Method: POST
# URL: http://127.0.0.1:5000/api/applications
# Headers:
#   - Content-Type: application/json
# Expected Request Body (JSON):
#   {
#       "company": "Google",                      (Required, string)
#       "role": "Software Engineer Intern",       (Required, string)
#       "applied_date": "2026-09-08",             (Optional, string 'YYYY-MM-DD', defaults to today)
#       "status": "Applied",                      (Optional, string, defaults to 'Applied')
#       "job_link": "https://example.com/job",    (Optional, string)
#       "resume_version": "v1.2"                  (Optional, string)
#   }
# Expected Response:
#   - HTTP Status: 201 Created (or 400 Bad Request on validation failure)
#   - Response Body: JSON object containing the newly created record and a success message
# ------------------------------------------------------------------------------
@app.route("/api/applications", methods=["POST"])
def create_application():
    # Check if the incoming request contains JSON data
    if not request.is_json:
        return jsonify({"error": "Request body must be JSON"}), 400

    data = request.get_json()

    # Validation: Ensure 'company' and 'role' are provided and not empty
    company = data.get("company", "").strip() if data.get("company") else None
    role = data.get("role", "").strip() if data.get("role") else None

    if not company or not role:
        return jsonify({
            "error": "Missing required fields. Both 'company' and 'role' are required."
        }), 400

    # Parse 'applied_date' if supplied, otherwise fallback to today's date
    applied_date_str = data.get("applied_date")
    if applied_date_str:
        try:
            # Parse 'YYYY-MM-DD' format
            applied_date = datetime.datetime.strptime(applied_date_str, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({
                "error": "Invalid date format for 'applied_date'. Please use 'YYYY-MM-DD'."
            }), 400
    else:
        applied_date = datetime.date.today()

    # Optional fields with sane defaults
    status = data.get("status", "Applied").strip() if data.get("status") else "Applied"
    if status not in ALLOWED_STATUSES:
        return jsonify({
            "error": f"Invalid status '{status}'. Allowed values are: {', '.join(ALLOWED_STATUSES)}"
        }), 400

    job_link = data.get("job_link")

    # Get user_id from session or from request JSON (optional)
    user_id = session.get("user_id") or data.get("user_id")

    # Create a new JobApplication instance with the parsed values
    new_application = JobApplication(
        user_id=user_id,
        company=company,
        role=role,
        applied_date=applied_date,
        status=status,
        job_link=job_link
    )

    try:
        # Add the new record to the database session and commit the transaction
        db.session.add(new_application)
        db.session.commit()

        # Return the created record along with HTTP 201 (Created)
        return jsonify({
            "message": "Job application created successfully!",
            "application": new_application.to_dict()
        }), 201

    except Exception as e:
        # Rollback the session in case of any database error to keep data consistent
        db.session.rollback()
        return jsonify({
            "error": "Failed to create application record.",
            "details": str(e)
        }), 500

@app.route("/api/applications/<int:id>", methods=["GET"])
def get_application_by_id(id):
    applications = db.session.get(JobApplication, id)
    if not applications:
        return jsonify({"error": f"Application with ID {id} not found."}), 404
    return jsonify(applications.to_dict()), 200


@app.route("/api/applications/<int:id>", methods=["DELETE"])
def delete_application_by_id(id):
    applications = db.session.get(JobApplication, id)
    if not applications:
        return jsonify({"error": f"Application with ID {id} not found"}), 404
    try:
        db.session.delete(applications)
        db.session.commit()
        return jsonify({"message": "Application deleted"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": "Failed to delete Application"}), 500


@app.route("/api/applications/<int:id>", methods=["PUT"])
def update_application_by_id(id):
    applications = db.session.get(JobApplication, id)
    if not applications:
        return jsonify({"error": "Application not found"}), 404
    data = request.get_json()
    try:
        if data.get("company"):
            applications.company = data.get("company")
        if data.get("role"):
            applications.role = data.get("role")
        if data.get("status"):
            new_status = str(data.get("status")).strip()
            if new_status not in ALLOWED_STATUSES:
                return jsonify({
                    "error": f"Invalid status '{new_status}'. Allowed values are: {', '.join(ALLOWED_STATUSES)}"
                }), 400
            applications.status = new_status
        if data.get("job_link"):
            applications.job_link = data.get("job_link")
        db.session.commit()
        return jsonify({"message": "Application updated successfully"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": "Failed to update Application"}), 500


@app.route("/api/applications/status/<status>", methods=["GET"])
def search_application_by_status(status):
    applications = JobApplication.query.filter_by(status=status).all()
    if not applications:
        return jsonify({"error": "No Application Found"}), 404
    application_data = [app_record.to_dict() for app_record in applications]
    return jsonify(application_data), 200


@app.route("/api/applications/company/<company>", methods=["GET"])
def search_application_by_company(company):
    applications = JobApplication.query.filter_by(company=company).all()
    if not applications:
        return jsonify({"error": "No Application Found"}), 404
    application_data = [app_data.to_dict() for app_data in applications]
    return jsonify(application_data), 200


@app.route("/api/applications/role/<role>", methods=["GET"])
def search_application_by_role(role):
    # Case-insensitive substring match for role (e.g. 'engineer' or 'frontend')
    applications = JobApplication.query.filter(JobApplication.role.ilike(f"%{role}%")).all()
    if not applications:
        return jsonify({"error": f"No applications found for role '{role}'"}), 404
    application_data = [app_data.to_dict() for app_data in applications]
    return jsonify(application_data), 200


@app.route("/api/applications/stats", methods=["GET"])
def get_application_stats():
    total = JobApplication.query.count()
    # Group by status to get breakdown counts
    status_counts = db.session.query(
        JobApplication.status, func.count(JobApplication.id)
    ).group_by(JobApplication.status).all()
    breakdown = {status: count for status, count in status_counts}

    unique_companies = db.session.query(func.count(func.distinct(JobApplication.company))).scalar() or 0

    return jsonify({
        "total_applications": total,
        "unique_companies": unique_companies,
        "status_breakdown": breakdown
    }), 200


@app.route("/api/applications/<int:id>/status", methods=["PATCH"])
def update_application_status(id):
    application = db.session.get(JobApplication, id)
    if not application:
        return jsonify({"error": f"Application with ID {id} not found"}), 404

    data = request.get_json()
    if not data or not data.get("status"):
        return jsonify({"error": "Missing 'status' in request body."}), 400

    new_status = str(data.get("status")).strip()
    if not new_status:
        return jsonify({"error": "'status' cannot be empty."}), 400
    if new_status not in ALLOWED_STATUSES:
        return jsonify({
            "error": f"Invalid status '{new_status}'. Allowed values are: {', '.join(ALLOWED_STATUSES)}"
        }), 400

    try:
        application.status = new_status
        db.session.commit()
        return jsonify({
            "message": "Status updated successfully",
            "application": application.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": "Failed to update status", "details": str(e)}), 500


@app.route("/api/applications/search", methods=["GET"])
def search_applications():
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify({"error": "Search query parameter 'q' is required. Example: /api/applications/search?q=google"}), 400

    applications = JobApplication.query.filter(
        or_(
            JobApplication.company.ilike(f"%{query}%"),
            JobApplication.role.ilike(f"%{query}%")
        )
    ).all()

    return jsonify({
        "query": query,
        "count": len(applications),
        "applications": [app_data.to_dict() for app_data in applications]
    }), 200


@app.route("/api/applications/recent", methods=["GET"])
def get_recent_applications():
    days_param = request.args.get("days", 7)
    try:
        days = int(days_param)
        if days <= 0:
            return jsonify({"error": "Parameter 'days' must be a positive number."}), 400
    except ValueError:
        return jsonify({"error": "Query parameter 'days' must be an integer."}), 400

    cutoff_date = datetime.date.today() - datetime.timedelta(days=days)
    applications = JobApplication.query.filter(
        JobApplication.applied_date >= cutoff_date
    ).order_by(JobApplication.applied_date.desc()).all()

    return jsonify({
        "days": days,
        "cutoff_date": cutoff_date.strftime("%Y-%m-%d"),
        "count": len(applications),
        "applications": [app_data.to_dict() for app_data in applications]
    }), 200



# ==============================================================================
# 4. APPLICATION RUNNER
# ==============================================================================

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5005))
    print("=" * 60)
    print("Starting Job/Internship Application Tracker...")
    print(f"Web Dashboard : http://127.0.0.1:{port}/")
    print(f"Register Page : http://127.0.0.1:{port}/register")
    print(f"Login Page    : http://127.0.0.1:{port}/login")
    print("=" * 60)
    app.run(debug=True, port=port)
    

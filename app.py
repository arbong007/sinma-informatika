import os, secrets, hashlib, hmac, smtplib, io, csv
from datetime import datetime, timedelta
from email.message import EmailMessage
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from openpyxl import load_workbook, Workbook

load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "development-only-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///sinma.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=int(os.getenv("SESSION_MINUTES", "15")))
db = SQLAlchemy(app)
csrf = CSRFProtect(app)

OTP_SECONDS = int(os.getenv("OTP_EXPIRE_SECONDS", "300"))
OTP_MAX = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))

class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nim = db.Column(db.String(30), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(180), nullable=False, index=True)
    program = db.Column(db.String(120), default="Teknik Informatika")
    active = db.Column(db.Boolean, default=True)

class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(180), nullable=False)
    credits = db.Column(db.Integer, default=3)

class Semester(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    is_active = db.Column(db.Boolean, default=False)

class Grade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey("course.id"), nullable=False)
    semester_id = db.Column(db.Integer, db.ForeignKey("semester.id"), nullable=False)
    lecturer = db.Column(db.String(150), default="")
    score = db.Column(db.Float, nullable=False)
    letter = db.Column(db.String(2), nullable=False)
    status = db.Column(db.String(30), nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    student = db.relationship("Student")
    course = db.relationship("Course")
    semester = db.relationship("Semester")
    __table_args__ = (db.UniqueConstraint("student_id","course_id","semester_id", name="uq_grade"),)

class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

class OTPRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    code_hash = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, default=0)
    used = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    student = db.relationship("Student")

class AccessLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nim = db.Column(db.String(30))
    event = db.Column(db.String(80))
    ip_address = db.Column(db.String(60))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def log_event(nim, event):
    db.session.add(AccessLog(nim=nim, event=event, ip_address=request.headers.get("X-Forwarded-For", request.remote_addr)))
    db.session.commit()

def grade_letter(score):
    if score >= 80: return "A"
    if score >= 75: return "AB"
    if score >= 70: return "B"
    if score >= 65: return "BC"
    if score >= 60: return "C"
    if score >= 50: return "D"
    return "E"

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

def send_otp_email(recipient, code):
    host = os.getenv("SMTP_HOST")
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    if not host or not username or not password:
        raise RuntimeError("Konfigurasi SMTP belum lengkap. Isi SMTP_HOST, SMTP_USERNAME, dan SMTP_PASSWORD pada .env.")
    msg = EmailMessage()
    msg["Subject"] = "Kode Verifikasi Portal Nilai Mahasiswa"
    msg["From"] = os.getenv("MAIL_FROM", username)
    msg["To"] = recipient
    msg.set_content(f"""Kode verifikasi Portal Nilai Mahasiswa Anda:

{code}

Kode berlaku selama 5 menit dan hanya dapat digunakan satu kali.
Jangan bagikan kode ini kepada siapa pun.

Jika Anda tidak meminta kode ini, abaikan email ini.
""")
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587"))) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.send_message(msg)

@app.context_processor
def inject_globals():
    return {"current_year": datetime.now().year}

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/request-otp", methods=["POST"])
def request_otp():
    nim = request.form.get("nim", "").strip()
    email = request.form.get("email", "").strip().lower()
    student = Student.query.filter_by(nim=nim, email=email, active=True).first()
    # Pesan dibuat generik agar keberadaan NIM/email tidak dapat ditebak.
    if not student:
        flash("Jika data cocok, kode verifikasi akan dikirim ke email terdaftar.", "info")
        return redirect(url_for("verify"))
    recent = OTPRequest.query.filter_by(student_id=student.id, used=False).filter(
        OTPRequest.created_at >= datetime.utcnow() - timedelta(minutes=1)
    ).first()
    if recent:
        flash("Permintaan kode baru dapat dilakukan setelah 1 menit.", "warning")
        return redirect(url_for("verify"))
    code = f"{secrets.randbelow(1000000):06d}"
    digest = hashlib.sha256(code.encode()).hexdigest()
    otp = OTPRequest(student_id=student.id, code_hash=digest,
                     expires_at=datetime.utcnow()+timedelta(seconds=OTP_SECONDS))
    db.session.add(otp)
    db.session.commit()
    try:
        send_otp_email(student.email, code)
        session["pending_student_id"] = student.id
        flash("Kode verifikasi telah dikirim jika data cocok. Periksa inbox atau folder spam.", "success")
        log_event(nim, "OTP_SENT")
    except Exception as exc:
        db.session.delete(otp)
        db.session.commit()
        app.logger.exception("Gagal mengirim OTP")
        flash("Email belum dapat dikirim. Hubungi administrator atau periksa konfigurasi SMTP.", "danger")
    return redirect(url_for("verify"))

@app.route("/verify", methods=["GET", "POST"])
def verify():
    if request.method == "POST":
        student_id = session.get("pending_student_id")
        code = request.form.get("otp", "").strip()
        otp = OTPRequest.query.filter_by(student_id=student_id, used=False).order_by(OTPRequest.created_at.desc()).first() if student_id else None
        if not otp or otp.expires_at < datetime.utcnow() or otp.attempts >= OTP_MAX:
            flash("Kode tidak valid atau sudah kedaluwarsa. Silakan minta kode baru.", "danger")
            return redirect(url_for("index"))
        otp.attempts += 1
        supplied = hashlib.sha256(code.encode()).hexdigest()
        if len(code) == 6 and hmac.compare_digest(otp.code_hash, supplied):
            otp.used = True
            db.session.commit()
            session.clear()
            session.permanent = True
            session["verified_student_id"] = student_id
            log_event(otp.student.nim, "OTP_VERIFIED")
            return redirect(url_for("student_portal"))
        db.session.commit()
        flash("Kode verifikasi salah.", "danger")
    return render_template("verify.html")

@app.route("/nilai")
def student_portal():
    student_id = session.get("verified_student_id")
    if not student_id:
        flash("Silakan verifikasi email terlebih dahulu.", "warning")
        return redirect(url_for("index"))
    student = db.session.get(Student, student_id)
    if not student or not student.active:
        session.clear()
        flash("Akses mahasiswa tidak tersedia.", "danger")
        return redirect(url_for("index"))
    semester_id = request.args.get("semester", type=int)
    semesters = Semester.query.order_by(Semester.id.desc()).all()
    if not semester_id:
        active = Semester.query.filter_by(is_active=True).first()
        semester_id = active.id if active else (semesters[0].id if semesters else None)
    grades = Grade.query.filter_by(student_id=student.id, semester_id=semester_id).all() if semester_id else []
    total_sks = sum(g.course.credits for g in grades)
    mutu = sum(g.score * g.course.credits for g in grades)
    ips = round(mutu / total_sks / 25 * 4, 2) if total_sks else 0
    return render_template("student.html", student=student, grades=grades, semesters=semesters,
                           selected_semester=semester_id, total_sks=total_sks, ips=ips)

@app.route("/logout")
def logout_student():
    sid = session.get("verified_student_id")
    student = db.session.get(Student, sid) if sid else None
    if student: log_event(student.nim, "STUDENT_LOGOUT")
    session.clear()
    flash("Sesi akses telah diakhiri.", "info")
    return redirect(url_for("index"))

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        admin = Admin.query.filter_by(username=request.form.get("username","").strip()).first()
        if admin and check_password_hash(admin.password_hash, request.form.get("password","")):
            session.clear()
            session["admin_id"] = admin.id
            session.permanent = True
            return redirect(url_for("admin_dashboard"))
        flash("Username atau password salah.", "danger")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    return render_template("admin.html", students=Student.query.count(), courses=Course.query.count(),
        semesters=Semester.query.count(), grades=Grade.query.count(),
        recent=AccessLog.query.order_by(AccessLog.created_at.desc()).limit(12).all())

@app.route("/admin/students", methods=["GET","POST"])
@admin_required
def students_admin():
    if request.method == "POST":
        nim=request.form["nim"].strip(); email=request.form["email"].strip().lower()
        existing=Student.query.filter_by(nim=nim).first()
        if existing:
            existing.name=request.form["name"].strip(); existing.email=email
            existing.program=request.form.get("program","Teknik Informatika").strip()
            existing.active=bool(request.form.get("active"))
        else:
            db.session.add(Student(nim=nim,name=request.form["name"].strip(),email=email,
                program=request.form.get("program","Teknik Informatika").strip(),active=bool(request.form.get("active"))))
        db.session.commit(); flash("Data mahasiswa disimpan.", "success")
        return redirect(url_for("students_admin"))
    return render_template("students.html", students=Student.query.order_by(Student.nim).all())

@app.route("/admin/courses", methods=["GET","POST"])
@admin_required
def courses_admin():
    if request.method == "POST":
        code=request.form["code"].strip().upper()
        c=Course.query.filter_by(code=code).first()
        if c: c.name=request.form["name"].strip(); c.credits=int(request.form["credits"])
        else: db.session.add(Course(code=code,name=request.form["name"].strip(),credits=int(request.form["credits"])))
        db.session.commit(); flash("Mata kuliah disimpan.", "success")
        return redirect(url_for("courses_admin"))
    return render_template("courses.html", courses=Course.query.order_by(Course.code).all())

@app.route("/admin/semesters", methods=["GET","POST"])
@admin_required
def semesters_admin():
    if request.method == "POST":
        name=request.form["name"].strip()
        s=Semester.query.filter_by(name=name).first()
        if not s: s=Semester(name=name); db.session.add(s)
        if request.form.get("active"):
            Semester.query.update({Semester.is_active:False}); s.is_active=True
        db.session.commit(); flash("Semester disimpan.", "success")
        return redirect(url_for("semesters_admin"))
    return render_template("semesters.html", semesters=Semester.query.order_by(Semester.id.desc()).all())

@app.route("/admin/grades", methods=["GET","POST"])
@admin_required
def grades_admin():
    if request.method == "POST":
        student=db.session.get(Student, int(request.form["student_id"]))
        course=db.session.get(Course, int(request.form["course_id"]))
        semester=db.session.get(Semester, int(request.form["semester_id"]))
        score=float(request.form["score"])
        if not (student and course and semester and 0 <= score <= 100):
            flash("Data nilai tidak valid.", "danger")
        else:
            g=Grade.query.filter_by(student_id=student.id,course_id=course.id,semester_id=semester.id).first()
            if not g:
                g=Grade(student_id=student.id,course_id=course.id,semester_id=semester.id); db.session.add(g)
            g.score=score; g.letter=grade_letter(score); g.status="Lulus" if score >= 50 else "Tidak Lulus"
            g.lecturer=request.form.get("lecturer","").strip()
            db.session.commit(); flash("Nilai berhasil disimpan.", "success")
        return redirect(url_for("grades_admin"))
    return render_template("grades.html", students=Student.query.order_by(Student.nim).all(),
        courses=Course.query.order_by(Course.code).all(), semesters=Semester.query.order_by(Semester.id.desc()).all(),
        grades=Grade.query.order_by(Grade.updated_at.desc()).limit(100).all())

@app.route("/admin/import", methods=["GET","POST"])
@admin_required
def import_grades():
    if request.method == "POST":
        file=request.files.get("file")
        if not file or not file.filename.lower().endswith(".xlsx"):
            flash("Pilih file Excel .xlsx.", "danger"); return redirect(url_for("import_grades"))
        try:
            wb=load_workbook(file, data_only=True); ws=wb.active
            headers=[str(c.value).strip().lower() if c.value is not None else "" for c in ws[1]]
            required=["nim","kode_mk","semester","nilai"]
            if not all(h in headers for h in required):
                raise ValueError("Header wajib: nim, kode_mk, semester, nilai. Header opsional: dosen.")
            idx={h:headers.index(h) for h in headers}
            count=0
            for row in ws.iter_rows(min_row=2, values_only=True):
                if not row or not row[idx["nim"]]: continue
                nim=str(row[idx["nim"]]).strip()
                code=str(row[idx["kode_mk"]]).strip().upper()
                sem=str(row[idx["semester"]]).strip()
                score=float(row[idx["nilai"]])
                student=Student.query.filter_by(nim=nim).first()
                course=Course.query.filter_by(code=code).first()
                semester=Semester.query.filter_by(name=sem).first()
                if not student or not course or not semester or not 0 <= score <= 100:
                    raise ValueError(f"Baris {count+2}: mahasiswa/mata kuliah/semester tidak ditemukan atau nilai tidak valid.")
                g=Grade.query.filter_by(student_id=student.id,course_id=course.id,semester_id=semester.id).first()
                if not g:
                    g=Grade(student_id=student.id,course_id=course.id,semester_id=semester.id); db.session.add(g)
                g.score=score; g.letter=grade_letter(score); g.status="Lulus" if score>=50 else "Tidak Lulus"
                g.lecturer=str(row[idx["dosen"]]) if "dosen" in idx and row[idx["dosen"]] else ""
                count+=1
            db.session.commit(); flash(f"Import selesai: {count} baris nilai diproses.", "success")
        except Exception as exc:
            db.session.rollback(); flash(f"Import gagal: {exc}", "danger")
        return redirect(url_for("import_grades"))
    return render_template("import.html")

@app.route("/admin/template")
@admin_required
def import_template():
    wb=Workbook(); ws=wb.active; ws.title="Nilai"
    ws.append(["nim","kode_mk","semester","nilai","dosen"])
    ws.append(["123450001","IF101","2026/2027 Ganjil",85,"Nama Dosen"])
    out=io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out, as_attachment=True, download_name="template_import_nilai.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.route("/admin/export")
@admin_required
def export_grades():
    wb=Workbook(); ws=wb.active; ws.title="Rekap Nilai"
    ws.append(["NIM","Nama","Email","Kode MK","Mata Kuliah","Semester","Nilai","Huruf","Status","Dosen"])
    for g in Grade.query.order_by(Grade.semester_id, Grade.student_id).all():
        ws.append([g.student.nim,g.student.name,g.student.email,g.course.code,g.course.name,
                   g.semester.name,g.score,g.letter,g.status,g.lecturer])
    out=io.BytesIO(); wb.save(out); out.seek(0)
    return send_file(out, as_attachment=True, download_name="rekap_nilai.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.route("/admin/seed-demo", methods=["POST"])
@admin_required
def seed_demo():
    if not Student.query.first():
        db.session.add(Student(nim="123450001",name="Mahasiswa Contoh",email="mahasiswa@example.com"))
    if not Course.query.first():
        db.session.add(Course(code="IF101",name="Algoritma dan Pemrograman",credits=3))
    if not Semester.query.first():
        db.session.add(Semester(name="2026/2027 Ganjil",is_active=True))
    db.session.commit()
    flash("Data contoh dibuat. Ganti dengan data resmi sebelum digunakan.", "success")
    return redirect(url_for("admin_dashboard"))

with app.app_context():
    db.create_all()
    username=os.getenv("ADMIN_USERNAME","admin")
    password=os.getenv("ADMIN_PASSWORD","")
    if password and not Admin.query.filter_by(username=username).first():
        db.session.add(Admin(username=username,password_hash=generate_password_hash(password)))
        db.session.commit()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG","0")=="1")

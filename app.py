import os, sqlite3, uuid
from functools import wraps
from flask import Flask, request, session, redirect, jsonify, render_template, abort, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'portal.db')
app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'local-demo-secret-change-before-deployment')
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', MAX_CONTENT_LENGTH=10 * 1024 * 1024)
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)
ALLOWED_EXTENSIONS = {'pdf','jpg','jpeg','png','gif','webp','txt','csv','doc','docx','xls','xlsx','ppt','pptx','odt','ods','odp','rtf'}
DEMO_USERS = [
 ('phd.student@mitwpu.demo', 'Student123!', 'Student', 'PHD101'),
 ('supervisor@mitwpu.demo', 'Super123!', 'Supervisor', None),
 ('admin@mitwpu.demo', 'Admin123!', 'Administrator', None),
]
STUDENTS = [
 ('PHD101','Aarav Sharma','CSE','Dr. Example A','Sample topic in data analytics','Progress monitoring','2027-02-01'),
 ('PHD102','Diya Patel','ECE','Dr. Example B','Sample topic in signal processing','Coursework','2027-01-10'),
 ('PHD103','Kabir Verma','Mechanical','Dr. Example A','Sample topic in materials','Presynopsis','2027-03-15'),
]
CHECKLIST = [
 ('DOC01','PET result record','Admission',1),('DOC02','Department interview result','Admission',1),('DOC03','Supervisor allocation record','Research registration',1),('DOC04','Coursework completion record','Coursework',1),('DOC05','Coursework examination result','Coursework',1),('DOC06','Research title approval record','Research registration',1),('DOC07','Registration letter','Research registration',1),('DOC08','Progress seminar report','Progress monitoring',1),('DOC09','Publication evidence','Progress monitoring',1),('DOC10','Presynopsis approval record','Presynopsis',1),('DOC11','Thesis submission record','Thesis',1),('DOC12','Reviewer comments and compliance report','Thesis',1)]
STATUSES = {
 'PHD101':['Approved','Approved','Approved','Approved','Approved','Approved','Approved','Submitted','Pending','Pending','Pending','Pending'],
 'PHD102':['Submitted','Pending','Pending','Pending','Pending','Pending','Pending','Pending','Pending','Pending','Pending','Pending'],
 'PHD103':['Approved','Approved','Approved','Approved','Approved','Approved','Approved','Approved','Submitted','Submitted','Pending','Pending']}

def connect_db():
    conn=sqlite3.connect(DB_PATH); conn.row_factory=sqlite3.Row; return conn

def init_db():
    with connect_db() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('Student','Supervisor','Administrator')),student_id TEXT,active INTEGER NOT NULL DEFAULT 1,login_id TEXT)''')
        # Support upgrading an earlier demo database.
        cols={r['name'] for r in db.execute('PRAGMA table_info(users)').fetchall()}
        if 'student_id' not in cols: db.execute('ALTER TABLE users ADD COLUMN student_id TEXT')
        if 'login_id' not in cols: db.execute('ALTER TABLE users ADD COLUMN login_id TEXT')
        db.execute('''CREATE TABLE IF NOT EXISTS students(id TEXT PRIMARY KEY,name TEXT NOT NULL,department TEXT NOT NULL,supervisor TEXT NOT NULL,title TEXT NOT NULL,stage TEXT NOT NULL,review TEXT, supervisor_email TEXT)''')
        student_cols={r['name'] for r in db.execute('PRAGMA table_info(students)').fetchall()}
        if 'supervisor_email' not in student_cols: db.execute('ALTER TABLE students ADD COLUMN supervisor_email TEXT')
        db.execute('''CREATE TABLE IF NOT EXISTS documents(key TEXT PRIMARY KEY,student_id TEXT NOT NULL,code TEXT NOT NULL,status TEXT NOT NULL,due TEXT,submitted TEXT,file TEXT,remarks TEXT,updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(student_id) REFERENCES students(id))''')
        document_cols={r['name'] for r in db.execute('PRAGMA table_info(documents)').fetchall()}
        if 'updated_at' not in document_cols: db.execute('ALTER TABLE documents ADD COLUMN updated_at TEXT')
        db.execute("UPDATE documents SET updated_at=COALESCE(updated_at, submitted, CURRENT_TIMESTAMP)")
        db.execute('''CREATE TABLE IF NOT EXISTS staff_attachments(id INTEGER PRIMARY KEY AUTOINCREMENT,student_id TEXT NOT NULL,code TEXT NOT NULL,stored_name TEXT NOT NULL,original_name TEXT NOT NULL,uploaded_by_user_id INTEGER NOT NULL,uploaded_by_name TEXT NOT NULL,uploaded_by_role TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(student_id) REFERENCES students(id))''')
        for email,pw,role,sid in DEMO_USERS:
            row=db.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()
            if row: db.execute('UPDATE users SET student_id=?,login_id=COALESCE(login_id,?) WHERE email=?',(sid,sid if role=='Student' else None,email))
            else: db.execute('INSERT INTO users(email,password_hash,role,student_id,login_id) VALUES(?,?,?,?,?)',(email,generate_password_hash(pw),role,sid,sid if role=='Student' else None))
        for s in STUDENTS:
            # Existing demo supervisor owns PHD101 and PHD103.
            supervisor_email = 'supervisor@mitwpu.demo' if s[0] in ('PHD101','PHD103') else None
            db.execute('INSERT OR IGNORE INTO students(id,name,department,supervisor,title,stage,review,supervisor_email) VALUES(?,?,?,?,?,?,?,?)', (*s, supervisor_email))
        db.execute("UPDATE students SET supervisor_email='supervisor@mitwpu.demo' WHERE id IN ('PHD101','PHD103') AND (supervisor_email IS NULL OR supervisor_email='')")
        # Ensure every preloaded/default scholar has a student login, not only PHD101.
        # This runs on every startup but never overwrites an existing custom login or password.
        for s in STUDENTS:
            sid = s[0]
            existing_login = db.execute("SELECT id FROM users WHERE role='Student' AND student_id=?", (sid,)).fetchone()
            if not existing_login:
                synthetic_email = sid.lower() + '@student.portal.local'
                email_taken = db.execute('SELECT id FROM users WHERE email=?', (synthetic_email,)).fetchone()
                if not email_taken:
                    db.execute('INSERT INTO users(email,password_hash,role,student_id,active,login_id) VALUES(?,?,?,?,1,?)',
                               (synthetic_email, generate_password_hash('Student123!'), 'Student', sid, sid))
        for sid,statuses in STATUSES.items():
            for i,(code,_,_,_) in enumerate(CHECKLIST):
                db.execute('INSERT OR IGNORE INTO documents(key,student_id,code,status,due,submitted,file,remarks) VALUES(?,?,?,?,?,?,?,?)',(sid+'_'+code,sid,code,statuses[i], '', '', '', ''))
init_db()

def login_required(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        if not session.get('user_id'):
            if request.path.startswith('/api/'): return jsonify({'ok':False,'error':'Please sign in first.'}),401
            return redirect('/')
        return fn(*a,**kw)
    return wrapped

def roles_required(*roles):
    def deco(fn):
        @wraps(fn)
        @login_required
        def wrapped(*a,**kw):
            if session.get('role') not in roles: abort(403)
            return fn(*a,**kw)
        return wrapped
    return deco

def visible_student_ids(db):
    role=session.get('role')
    if role in ('Administrator', 'Supervisor'):
        # This educational demo uses one shared scholar register for admin and supervisors.
        # Every scholar added by either role appears in both dashboards.
        return [r['id'] for r in db.execute('SELECT id FROM students ORDER BY id').fetchall()]
    if role=='Student': return [session.get('student_id')] if session.get('student_id') else []
    return []

def can_access_student(db, student_id):
    return student_id in visible_student_ids(db)

@app.get('/')
def home(): return render_template('portal.html',user_email=session.get('email'),user_role=session.get('role'))

@app.post('/api/login')
def api_login():
    data=request.get_json(silent=True) or request.form
    identifier=str(data.get('identifier',data.get('email',''))).strip(); password=str(data.get('password','')); role=str(data.get('role',''))
    if not identifier or not password or not role: return jsonify({'ok':False,'error':'Enter your login ID/email, password, and choose a role.'}),400
    with connect_db() as db:
        if role=='Student': user=db.execute("SELECT * FROM users WHERE login_id=? AND role='Student' AND active=1",(identifier.upper(),)).fetchone()
        else: user=db.execute('SELECT * FROM users WHERE email=? AND active=1',(identifier.lower(),)).fetchone()
        student_name=None
        if user and user['student_id']:
            sr=db.execute('SELECT name FROM students WHERE id=?',(user['student_id'],)).fetchone(); student_name=sr['name'] if sr else None
    if not user or not check_password_hash(user['password_hash'],password) or user['role']!=role:
        return jsonify({'ok':False,'error':'Login ID/email, password, or selected role is incorrect.'}),401
    session.clear(); session['user_id']=user['id']; session['email']=user['email']; session['role']=user['role']; session['student_id']=user['student_id']; session['login_id']=user['login_id']
    return jsonify({'ok':True,'email':user['email'],'role':user['role'],'student_id':user['student_id'],'student_name':student_name,'login_id':user['login_id']})

@app.post('/api/logout')
def api_logout(): session.clear(); return jsonify({'ok':True})

@app.get('/api/me')
@login_required
def api_me():
    with connect_db() as db:
        user=db.execute('SELECT login_id,student_id FROM users WHERE id=?',(session['user_id'],)).fetchone()
        sr=db.execute('SELECT name FROM students WHERE id=?',(user['student_id'],)).fetchone() if user and user['student_id'] else None
    return jsonify({'ok':True,'email':session['email'],'role':session['role'],'login_id':user['login_id'] if user else None,'student_id':user['student_id'] if user else None,'student_name':sr['name'] if sr else None})

@app.get('/api/portal-data')
@login_required
def portal_data():
    with connect_db() as db:
        ids=visible_student_ids(db)
        if not ids: return jsonify({'ok':True,'students':[],'docs':[]})
        marks=','.join('?' for _ in ids)
        students=[dict(r) for r in db.execute(f'SELECT id,name,department,supervisor,title,stage,review FROM students WHERE id IN ({marks}) ORDER BY id',ids).fetchall()]
        docs=[dict(r) for r in db.execute(f'SELECT key,student_id AS studentId,code,status,due,submitted,file,remarks,updated_at FROM documents WHERE student_id IN ({marks}) ORDER BY student_id,code',ids).fetchall()]
        attachments=[dict(r) for r in db.execute(f'''SELECT id,student_id AS studentId,code,stored_name,original_name,uploaded_by_name,uploaded_by_role,created_at FROM staff_attachments WHERE student_id IN ({marks}) ORDER BY created_at DESC,id DESC''',ids).fetchall()]
    return jsonify({'ok':True,'students':students,'docs':docs,'attachments':attachments,'role':session['role']})

@app.post('/api/students')
@roles_required('Administrator')
def create_student():
    data=request.get_json(silent=True) or {}
    sid=str(data.get('id','')).strip().upper()
    name=str(data.get('name','')).strip()
    department=str(data.get('department','')).strip()
    title=str(data.get('title','')).strip() or 'Not specified'
    stage=str(data.get('stage','Admission')).strip() or 'Admission'
    review=str(data.get('review','')).strip()
    if not sid or not name or not department:
        return jsonify({'ok':False,'error':'Student ID, full name, and department are required.'}),400
    if len(sid)>30 or len(name)>120:
        return jsonify({'ok':False,'error':'Student ID or name is too long.'}),400
    if department not in ('CSE','ECE','Mechanical','Other'):
        return jsonify({'ok':False,'error':'Choose a valid department.'}),400
    if stage not in ('Admission','Coursework','Research registration','Progress monitoring','Presynopsis','Thesis','Defense'):
        return jsonify({'ok':False,'error':'Choose a valid research stage.'}),400
    if session['role']=='Supervisor':
        supervisor_email=session['email']
        supervisor_name=str(data.get('supervisor','')).strip() or 'Assigned Supervisor'
    else:
        supervisor_email=str(data.get('supervisor_email','')).strip().lower() or None
        supervisor_name=str(data.get('supervisor','')).strip() or 'Unassigned'
    with connect_db() as db:
        if db.execute('SELECT 1 FROM students WHERE id=?',(sid,)).fetchone():
            return jsonify({'ok':False,'error':'That student ID already exists.'}),409
        db.execute('INSERT INTO students(id,name,department,supervisor,title,stage,review,supervisor_email) VALUES(?,?,?,?,?,?,?,?)',(sid,name,department,supervisor_name,title,stage,review,supervisor_email))
        for code,_,_,_ in CHECKLIST:
            db.execute('INSERT INTO documents(key,student_id,code,status,due,submitted,file,remarks) VALUES(?,?,?,?,?,?,?,?)',(sid+'_'+code,sid,code,'Pending','','','',''))
        # Automatically create a student login for every new scholar.
        # Login ID defaults to the student ID; admin can change/reset it later.
        synthetic_email=sid.lower()+'@student.portal.local'
        db.execute('INSERT INTO users(email,password_hash,role,student_id,active,login_id) VALUES(?,?,?,?,1,?)',
                   (synthetic_email,generate_password_hash('Student123!'),'Student',sid,sid))
    return jsonify({'ok':True,'student':{'id':sid,'name':name,'department':department,'supervisor':supervisor_name,'title':title,'stage':stage,'review':review},'student_login':{'login_id':sid,'default_password':'Student123!'}}),201

@app.put('/api/students/<old_sid>')
@roles_required('Supervisor','Administrator')
def update_student(old_sid):
    data=request.get_json(silent=True) or {}
    old_sid=str(old_sid).strip().upper()
    sid=str(data.get('id','')).strip().upper()
    name=str(data.get('name','')).strip()
    department=str(data.get('department','')).strip()
    title=str(data.get('title','')).strip() or 'Not specified'
    stage=str(data.get('stage','Admission')).strip() or 'Admission'
    review=str(data.get('review','')).strip()
    if not sid or not name or not department:
        return jsonify({'ok':False,'error':'Student ID, full name, and department are required.'}),400
    if len(sid)>30 or len(name)>120:
        return jsonify({'ok':False,'error':'Student ID or name is too long.'}),400
    if department not in ('CSE','ECE','Mechanical','Other'):
        return jsonify({'ok':False,'error':'Choose a valid department.'}),400
    if stage not in ('Admission','Coursework','Research registration','Progress monitoring','Presynopsis','Thesis','Defense'):
        return jsonify({'ok':False,'error':'Choose a valid research stage.'}),400
    with connect_db() as db:
        existing=db.execute('SELECT * FROM students WHERE id=?',(old_sid,)).fetchone()
        if not existing:
            return jsonify({'ok':False,'error':'Scholar not found. Refresh the dashboard and try again.'}),404
        if sid != old_sid and db.execute('SELECT 1 FROM students WHERE id=?',(sid,)).fetchone():
            return jsonify({'ok':False,'error':'That student ID is already assigned to another scholar.'}),409
        # Preserve the existing supervisor assignment while updating editable profile fields.
        supervisor_name=str(data.get('supervisor','')).strip() or existing['supervisor'] or 'Unassigned'
        if sid != old_sid:
            # Update dependent records and the student login as one database transaction.
            doc_rows=db.execute('SELECT key,code FROM documents WHERE student_id=?',(old_sid,)).fetchall()
            for doc in doc_rows:
                new_key=sid+'_'+doc['code']
                if new_key != doc['key'] and db.execute('SELECT 1 FROM documents WHERE key=?',(new_key,)).fetchone():
                    return jsonify({'ok':False,'error':'Could not change the ID because document keys would conflict.'}),409
            db.execute('UPDATE documents SET student_id=? WHERE student_id=?',(sid,old_sid))
            for doc in doc_rows:
                new_key=sid+'_'+doc['code']
                if new_key != doc['key']:
                    db.execute('UPDATE documents SET key=? WHERE key=?',(new_key,doc['key']))
            db.execute("UPDATE users SET student_id=? WHERE role='Student' AND student_id=?",(sid,old_sid))
            db.execute("UPDATE users SET login_id=?,email=? WHERE role='Student' AND student_id=? AND login_id=?",(sid,sid.lower()+'@student.portal.local',sid,old_sid))
            db.execute('DELETE FROM students WHERE id=?',(old_sid,))
            db.execute('INSERT INTO students(id,name,department,supervisor,title,stage,review,supervisor_email) VALUES(?,?,?,?,?,?,?,?)',(sid,name,department,supervisor_name,title,stage,review,existing['supervisor_email']))
        else:
            db.execute('UPDATE students SET name=?,department=?,supervisor=?,title=?,stage=?,review=? WHERE id=?',(name,department,supervisor_name,title,stage,review,old_sid))
        # Keep the signed-in student's session in sync if this route is ever used by that role.
        if session.get('student_id') == old_sid and sid != old_sid:
            session['student_id']=sid
    return jsonify({'ok':True,'student':{'id':sid,'name':name,'department':department,'supervisor':supervisor_name,'title':title,'stage':stage,'review':review}})

@app.post('/api/document-update')
@login_required
def document_update():
    data=request.get_json(silent=True) or {}; key=str(data.get('key',''))
    with connect_db() as db:
        row=db.execute('SELECT * FROM documents WHERE key=?',(key,)).fetchone()
        if not row: return jsonify({'ok':False,'error':'Document record not found.'}),404
        if not can_access_student(db,row['student_id']): abort(403)
        if session['role']=='Student' and data.get('status') not in ('Submitted','Pending'):
            return jsonify({'ok':False,'error':'Students can submit documents but cannot approve them.'}),403
        status=str(data.get('status',row['status']))
        if status not in ('Pending','Submitted','Approved','Not Required'): return jsonify({'ok':False,'error':'Invalid status.'}),400
        # Staff attachments use a separate table and must never overwrite a scholar's submitted file.
        file_value=str(data.get('file','')) if session['role']=='Student' else row['file']
        db.execute('UPDATE documents SET status=?,due=?,submitted=?,file=?,remarks=?,updated_at=CURRENT_TIMESTAMP WHERE key=?',(status,str(data.get('due',row['due'] or '')),str(data.get('submitted',row['submitted'] or '')),file_value,str(data.get('remarks',row['remarks'] or '')),key))
    return jsonify({'ok':True})

def allowed_file(filename): return '.' in filename and filename.rsplit('.',1)[1].lower() in ALLOWED_EXTENSIONS

@app.post('/api/upload')
@roles_required('Student')
def upload_document():
    uploaded=request.files.get('document'); key=request.form.get('key','')
    if not uploaded or not uploaded.filename: return jsonify({'ok':False,'error':'Choose a PDF, JPG, JPEG, or PNG file first.'}),400
    if not allowed_file(uploaded.filename): return jsonify({'ok':False,'error':'Only PDF, JPG, JPEG, and PNG files are allowed.'}),400
    with connect_db() as db:
        doc=db.execute('SELECT * FROM documents WHERE key=?',(key,)).fetchone()
        if not doc: return jsonify({'ok':False,'error':'Document record not found.'}),404
        if not can_access_student(db,doc['student_id']): abort(403)
    saved=uuid.uuid4().hex+'_'+secure_filename(uploaded.filename)
    uploaded.save(os.path.join(UPLOAD_DIR,saved))
    return jsonify({'ok':True,'filename':saved,'url':'/uploads/'+saved})

@app.post('/api/staff-attachment')
@roles_required('Supervisor','Administrator')
def staff_attachment_upload():
    uploaded=request.files.get('document')
    sid=str(request.form.get('student_id','')).strip().upper()
    code=str(request.form.get('code','')).strip()
    if not uploaded or not uploaded.filename:
        return jsonify({'ok':False,'error':'Choose a file to attach.'}),400
    if not allowed_file(uploaded.filename):
        return jsonify({'ok':False,'error':'Only PDF, JPG, JPEG, and PNG files are allowed.'}),400
    with connect_db() as db:
        scholar=db.execute('SELECT id FROM students WHERE id=?',(sid,)).fetchone()
        if not scholar or not can_access_student(db,sid): abort(403)
        if not db.execute('SELECT 1 FROM documents WHERE student_id=? AND code=?',(sid,code)).fetchone():
            return jsonify({'ok':False,'error':'Choose a valid work/document item for this scholar.'}),400
        user=db.execute('SELECT email,role FROM users WHERE id=?',(session['user_id'],)).fetchone()
        # Show a human-readable sender name in the student's notification.
        if user['role']=='Supervisor':
            assigned=db.execute('SELECT supervisor FROM students WHERE id=?',(sid,)).fetchone()
            sender=(assigned['supervisor'] if assigned and assigned['supervisor'] else user['email'])
            if sender in ('Assigned Supervisor','Unassigned'): sender=user['email'].split('@')[0].replace('.',' ').title()
        else:
            sender='Administrator'
        stored=uuid.uuid4().hex+'_'+secure_filename(uploaded.filename)
        uploaded.save(os.path.join(UPLOAD_DIR,stored))
        cur=db.execute('''INSERT INTO staff_attachments(student_id,code,stored_name,original_name,uploaded_by_user_id,uploaded_by_name,uploaded_by_role)
                          VALUES(?,?,?,?,?,?,?)''',(sid,code,stored,secure_filename(uploaded.filename),session['user_id'],sender,user['role']))
        attachment_id=cur.lastrowid
    return jsonify({'ok':True,'attachment':{'id':attachment_id,'studentId':sid,'code':code,'stored_name':stored,'original_name':secure_filename(uploaded.filename),'uploaded_by_name':sender,'uploaded_by_role':session['role']}}),201

@app.get('/uploads/<path:filename>')
@login_required
def uploaded_file(filename):
    # Uploaded files are tied to document records; check ownership on every read.
    with connect_db() as db:
        row=db.execute('SELECT student_id FROM documents WHERE file LIKE ?',(f'%/{filename}',)).fetchone()
        if not row: row=db.execute('SELECT student_id FROM staff_attachments WHERE stored_name=?',(filename,)).fetchone()
        if not row or not can_access_student(db,row['student_id']): abort(403)
    return send_from_directory(UPLOAD_DIR,filename,as_attachment=False)

@app.get('/api/admin/users')
@roles_required('Administrator')
def admin_users():
    with connect_db() as db:
        rows=db.execute('SELECT u.id,u.email,u.role,u.active,u.login_id,u.student_id,s.name AS student_name FROM users u LEFT JOIN students s ON s.id=u.student_id ORDER BY u.id').fetchall()
    return jsonify([dict(r) for r in rows])

@app.post('/api/admin/student-login')
@roles_required('Administrator')
def assign_student_login():
    data=request.get_json(silent=True) or {}
    sid=str(data.get('student_id','')).strip().upper()
    login_id=str(data.get('login_id','')).strip().upper()
    password=str(data.get('password',''))
    if not sid or not login_id or len(password)<8:
        return jsonify({'ok':False,'error':'Choose a scholar, enter a login ID, and use a password with at least 8 characters.'}),400
    if len(login_id)>40 or not login_id.replace('-','').replace('_','').isalnum():
        return jsonify({'ok':False,'error':'Login ID may contain letters, numbers, hyphens, and underscores only.'}),400
    with connect_db() as db:
        scholar=db.execute('SELECT id,name FROM students WHERE id=?',(sid,)).fetchone()
        if not scholar: return jsonify({'ok':False,'error':'Select an existing scholar first.'}),404
        duplicate=db.execute("SELECT id FROM users WHERE login_id=? AND NOT (role='Student' AND student_id=?)",(login_id,sid)).fetchone()
        if duplicate: return jsonify({'ok':False,'error':'That login ID is already assigned to another account.'}),409
        existing=db.execute("SELECT id,email FROM users WHERE role='Student' AND student_id=?",(sid,)).fetchone()
        if existing:
            db.execute('UPDATE users SET email=?,login_id=?,password_hash=?,active=1 WHERE id=?',(login_id.lower()+'@student.portal.local',login_id,generate_password_hash(password),existing['id']))
        else:
            synthetic_email=login_id.lower()+'@student.portal.local'
            # Avoid an internal email collision if the login ID is changed later.
            db.execute('INSERT INTO users(email,password_hash,role,student_id,active,login_id) VALUES(?,?,?,?,1,?)',(synthetic_email,generate_password_hash(password),'Student',sid,login_id))
    return jsonify({'ok':True,'student_id':sid,'student_name':scholar['name'],'login_id':login_id}),201

@app.errorhandler(403)
def forbidden(_):
    if request.path.startswith('/api/'): return jsonify({'ok':False,'error':'Your account does not have permission for this action.'}),403
    return '403 — Your account does not have permission to access this page.',403
@app.errorhandler(413)
def too_large(_): return jsonify({'ok':False,'error':'File is too large. Maximum upload size is 10 MB.'}),413
if __name__=='__main__': app.run(debug=os.environ.get('FLASK_DEBUG')=='1',host='127.0.0.1',port=int(os.environ.get('PORT',5000)))

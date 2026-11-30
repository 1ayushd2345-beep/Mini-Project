# MIT-WPU Ph.D. Research Portal — educational prototype

## Run locally
1. Install Python 3.10+ if needed.
2. Open a terminal/Jupyter Notebook in this folder.
3. Run `python -m pip install -r requirements.txt`.
4. Run `python app.py` (or use `%run app.py` in Jupyter).
5. Open http://127.0.0.1:5000. Keep the server running while using the site.

## Demo accounts
- Student Login ID: `PHD101` / password `Student123!`
- Supervisor email: `supervisor@mitwpu.demo` / password `Super123!`
- Administrator email: `admin@mitwpu.demo` / password `Admin123!`

## Assigning a student login
Sign in as Administrator, open **Checklist settings**, and use **Student login management**. Select an existing scholar, set a Login ID (for example `PHD410`) and a password of at least 8 characters, then click **Assign / reset login**. The scholar signs in by selecting Student and entering that Login ID and password. The student dashboard displays the scholar's name and student ID. Login IDs and password hashes are stored in the local SQLite database.

Supervisors can add scholar records, but an administrator assigns the student's login credentials. Student accounts can only access their own scholar record and document checklist; supervisors see their assigned scholars; administrators can see all records.

This is an independent educational prototype, not an official MIT-WPU service. Do not use real or confidential student data or deploy it publicly without a security review, secure secret key, HTTPS, password-reset process, and operational safeguards.


## Shared scholar register and automatic student login

This demo uses a shared scholar register: all scholars appear in both Administrator and Supervisor dashboards. Whenever either role creates a scholar, the portal automatically creates that student's login using the Student ID as the Login ID and `Student123!` as the initial demo password. The Administrator can later change the Login ID or reset the password in Student Login Management. This default password is for local demonstration only; reset it before using any real data.


### Editing scholar profiles

In the Scholars section, administrators and supervisors can select **Edit** beside a scholar to update the name, Student ID, department, supervisor name, research title, stage, and review date. Student ID changes are checked for duplicates and update associated document records and the student's default Login ID when it matched the old Student ID. If the scholar has a custom Login ID, that custom ID is retained.


## Latest role and attachment behavior
- Only Administrators can create new scholar records. Supervisors can view and update existing scholar profiles and attach files to a scholar's work.
- Files uploaded by scholars remain in the scholar-submitted file field. Supervisor/administrator attachments are stored in a separate SQLite table and do not replace scholar uploads.
- Staff attachments are linked to a checklist work item and shown in the scholar's profile. Students see a notification from the supervisor (with the supervisor name) or administrator when a file is attached.
- Supported file types include PDF, common images, Office documents, text, and CSV; maximum upload size is 10 MB.
# Mini-Project

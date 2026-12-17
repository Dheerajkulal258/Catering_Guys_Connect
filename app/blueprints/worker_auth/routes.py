import os
import uuid
from datetime import datetime

from bson import ObjectId
from flask import (current_app, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from app.blueprints.worker_auth import worker_auth_bp
from app.extensions import mongo
from app.models.worker import WorkerUser

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def _allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _save_profile_picture(file):
    """Save uploaded profile picture and return the relative filename."""
    ext = file.filename.rsplit('.', 1)[1].lower()
    filename = f"worker_{uuid.uuid4().hex}.{ext}"
    upload_folder = current_app.config.get(
        'UPLOAD_FOLDER', os.path.join('app', 'static', 'uploads', 'profiles')
    )
    os.makedirs(upload_folder, exist_ok=True)
    file.save(os.path.join(upload_folder, filename))
    return filename


def _generate_worker_id():
    """Generate a unique sequential Worker ID like WRK-00042."""
    count = mongo.db.workers.count_documents({})
    return f"WRK-{(count + 1):05d}"


# ---------------------------------------------------------------------------
# REGISTER
# ---------------------------------------------------------------------------

@worker_auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated and isinstance(current_user, WorkerUser):
        return redirect(url_for('workers.dashboard'))

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        phone = request.form.get('phone', '').strip()
        whatsapp = request.form.get('whatsapp', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        address = request.form.get('address', '').strip()
        city = request.form.get('city', '').strip()
        skills_raw = request.form.get('skills', '').strip()
        experience = request.form.get('experience', '').strip()
        preferred_location = request.form.get('preferred_location', '').strip()
        daily_salary_expectation = request.form.get('daily_salary_expectation', '0').strip()
        availability = request.form.get('availability', 'available')
        bank_account_number = request.form.get('bank_account_number', '').strip()
        upi_id = request.form.get('upi_id', '').strip()

        # --- Validation ---
        errors = []
        if not full_name:
            errors.append('Full name is required.')
        if not phone:
            errors.append('Phone number is required.')
        if not email:
            errors.append('Email address is required.')
        if not password:
            errors.append('Password is required.')
        if password != confirm_password:
            errors.append('Passwords do not match.')
        if len(password) < 8:
            errors.append('Password must be at least 8 characters long.')

        if not errors:
            # Uniqueness checks
            if mongo.db.workers.find_one({'phone': phone}):
                errors.append('A worker with this phone number already exists.')
            if mongo.db.workers.find_one({'email': email}):
                errors.append('A worker with this email already exists.')

        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template('worker_auth/register.html', form_data=request.form)

        # --- Profile picture ---
        profile_picture = None
        file = request.files.get('profile_picture')
        if file and file.filename and _allowed_file(file.filename):
            try:
                profile_picture = _save_profile_picture(file)
            except Exception as exc:
                flash(f'Profile picture upload failed: {exc}', 'warning')

        # --- Parse skills ---
        skills = [s.strip() for s in skills_raw.split(',') if s.strip()]

        # --- Build document ---
        try:
            salary = float(daily_salary_expectation)
        except (ValueError, TypeError):
            salary = 0.0

        worker_doc = {
            'worker_id': _generate_worker_id(),
            'full_name': full_name,
            'phone': phone,
            'whatsapp': whatsapp or phone,
            'email': email,
            'password_hash': generate_password_hash(password),
            'address': address,
            'city': city,
            'skills': skills,
            'experience': experience,
            'preferred_location': preferred_location,
            'daily_salary_expectation': salary,
            'daily_salary': salary,
            'hourly_salary': 0,
            'salary_type': 'daily',
            'bank_account_number': bank_account_number,
            'upi_id': upi_id,
            'availability': availability,
            'profile_picture': profile_picture,
            'status': 'active',
            'total_events': 0,
            'total_earnings': 0.0,
            'rating': 0.0,
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow(),
        }

        result = mongo.db.workers.insert_one(worker_doc)
        flash('Registration successful! You can now log in.', 'success')
        return redirect(url_for('worker_auth.login'))

    return render_template('worker_auth/register.html', form_data={})


# ---------------------------------------------------------------------------
# LOGIN
# ---------------------------------------------------------------------------

@worker_auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated and isinstance(current_user, WorkerUser):
        return redirect(url_for('workers.dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Please enter your email and password.', 'warning')
            return render_template('worker_auth/login.html')

        worker_data = mongo.db.workers.find_one({'email': email})
        if not worker_data:
            flash('No account found with that email address.', 'danger')
            return render_template('worker_auth/login.html')

        if worker_data.get('status') != 'active':
            flash('Your account has been deactivated. Please contact admin.', 'danger')
            return render_template('worker_auth/login.html')

        if not check_password_hash(worker_data.get('password_hash', ''), password):
            flash('Incorrect password. Please try again.', 'danger')
            return render_template('worker_auth/login.html')

        worker_user = WorkerUser(worker_data)
        login_user(worker_user, remember=True)
        flash(f'Welcome back, {worker_user.full_name}!', 'success')

        next_page = request.args.get('next')
        return redirect(next_page or url_for('workers.dashboard'))

    return render_template('worker_auth/login.html')


# ---------------------------------------------------------------------------
# LOGOUT
# ---------------------------------------------------------------------------

@worker_auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('worker_auth.login'))


# ---------------------------------------------------------------------------
# CHANGE PASSWORD
# ---------------------------------------------------------------------------

@worker_auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if not isinstance(current_user, WorkerUser):
        flash('Please log in with a worker account.', 'warning')
        return redirect(url_for('worker_auth.login'))
    if request.method == 'POST':
        old_password = request.form.get('old_password', '')
        new_password = request.form.get('new_password', '')
        confirm_new = request.form.get('confirm_new_password', '')

        worker_data = mongo.db.workers.find_one({'_id': ObjectId(current_user.id)})
        if not worker_data:
            flash('Worker record not found.', 'danger')
            return redirect(url_for('workers.dashboard'))

        if not check_password_hash(worker_data.get('password_hash', ''), old_password):
            flash('Current password is incorrect.', 'danger')
            return render_template('worker_auth/change_password.html')

        if new_password != confirm_new:
            flash('New passwords do not match.', 'danger')
            return render_template('worker_auth/change_password.html')

        if len(new_password) < 8:
            flash('Password must be at least 8 characters.', 'danger')
            return render_template('worker_auth/change_password.html')

        mongo.db.workers.update_one(
            {'_id': ObjectId(current_user.id)},
            {'$set': {
                'password_hash': generate_password_hash(new_password),
                'updated_at': datetime.utcnow()
            }}
        )
        flash('Password changed successfully!', 'success')
        return redirect(url_for('workers.dashboard'))

    return render_template('worker_auth/change_password.html')


# ---------------------------------------------------------------------------
# PROFILE (view + edit)  — also accessible via workers blueprint
# ---------------------------------------------------------------------------

@worker_auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    worker_data = mongo.db.workers.find_one({'_id': ObjectId(current_user.id)})

    if request.method == 'POST':
        updates = {}

        for field in ('full_name', 'phone', 'whatsapp', 'address', 'city',
                      'preferred_location', 'experience', 'availability',
                      'bank_account_number', 'upi_id'):
            val = request.form.get(field, '').strip()
            if val or field in ('bank_account_number', 'upi_id'):
                updates[field] = val

        skills_raw = request.form.get('skills', '').strip()
        updates['skills'] = [s.strip() for s in skills_raw.split(',') if s.strip()]

        try:
            updates['daily_salary_expectation'] = float(
                request.form.get('daily_salary_expectation', worker_data.get('daily_salary_expectation', 0))
            )
            updates['daily_salary'] = updates['daily_salary_expectation']
        except (ValueError, TypeError):
            pass

        file = request.files.get('profile_picture')
        if file and file.filename and _allowed_file(file.filename):
            try:
                updates['profile_picture'] = _save_profile_picture(file)
            except Exception as exc:
                flash(f'Photo upload failed: {exc}', 'warning')

        updates['updated_at'] = datetime.utcnow()
        mongo.db.workers.update_one({'_id': ObjectId(current_user.id)}, {'$set': updates})
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('workers.profile'))

    return render_template('worker/profile.html', worker=worker_data)

from datetime import datetime
from bson import ObjectId
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from app.blueprints.auth import auth_bp
from app.extensions import mongo
from app.models.user import AdminUser


def _is_admin():
    return current_user.is_authenticated and isinstance(current_user, AdminUser)


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if _is_admin():
        return redirect(url_for('admin.dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Please enter both email and password.', 'warning')
            return render_template('auth/login.html')

        admin_data = mongo.db.admins.find_one({'email': email})
        if not admin_data or not check_password_hash(admin_data.get('password_hash', ''), password):
            flash('Invalid admin email or password.', 'danger')
            return render_template('auth/login.html')

        mongo.db.admins.update_one(
            {'_id': admin_data['_id']},
            {'$set': {'last_login': datetime.utcnow()}}
        )

        admin_user = AdminUser(admin_data)
        login_user(admin_user, remember=True)
        flash(f'Welcome back, {admin_user.name}!', 'success')

        next_page = request.args.get('next')
        if next_page and next_page.startswith('/admin'):
            return redirect(next_page)
        return redirect(url_for('admin.dashboard'))

    return render_template('auth/login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if not _is_admin():
        flash('Admin access required.', 'danger')
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        old_password = request.form.get('old_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        admin_data = mongo.db.admins.find_one({'_id': ObjectId(current_user.id)})
        if not admin_data or not check_password_hash(admin_data.get('password_hash', ''), old_password):
            flash('Current password is incorrect.', 'danger')
            return render_template('auth/change_password.html')

        if len(new_password) < 8:
            flash('New password must be at least 8 characters long.', 'danger')
            return render_template('auth/change_password.html')

        if new_password != confirm_password:
            flash('New passwords do not match.', 'danger')
            return render_template('auth/change_password.html')

        mongo.db.admins.update_one(
            {'_id': admin_data['_id']},
            {'$set': {
                'password_hash': generate_password_hash(new_password),
                'updated_at': datetime.utcnow()
            }}
        )
        flash('Password updated successfully.', 'success')
        return redirect(url_for('auth.profile'))

    return render_template('auth/change_password.html')


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if not _is_admin():
        flash('Admin access required.', 'danger')
        return redirect(url_for('auth.login'))

    admin_data = mongo.db.admins.find_one({'_id': ObjectId(current_user.id)})
    if not admin_data:
        flash('Admin profile not found.', 'danger')
        return redirect(url_for('admin.dashboard'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()

        if not name or not email:
            flash('Name and email are required.', 'danger')
            return render_template('auth/profile.html', admin=admin_data)

        existing = mongo.db.admins.find_one({'email': email, '_id': {'$ne': admin_data['_id']}})
        if existing:
            flash('Another admin already uses this email.', 'danger')
            return render_template('auth/profile.html', admin=admin_data)

        mongo.db.admins.update_one(
            {'_id': admin_data['_id']},
            {'$set': {
                'name': name,
                'email': email,
                'phone': phone,
                'updated_at': datetime.utcnow()
            }}
        )
        flash('Profile updated successfully.', 'success')
        return redirect(url_for('auth.profile'))

    return render_template('auth/profile.html', admin=admin_data)

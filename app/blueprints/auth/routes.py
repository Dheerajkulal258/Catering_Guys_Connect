from flask import render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from app.blueprints.auth import auth_bp


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    # Stub — full implementation added by auth agent
    return render_template('auth/login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth.login'))


@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    return 'Change Password — coming soon', 200


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    return 'Admin Profile — coming soon', 200

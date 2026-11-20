from flask import render_template, redirect, url_for
from flask_login import logout_user, login_required
from app.blueprints.worker_auth import worker_auth_bp


@worker_auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    return render_template('worker_auth/register.html')


@worker_auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    return render_template('worker_auth/login.html')


@worker_auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('worker_auth.login'))

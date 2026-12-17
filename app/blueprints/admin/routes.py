from datetime import datetime
from functools import wraps

from bson import ObjectId
from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.security import generate_password_hash

from app.blueprints.admin import admin_bp
from app.extensions import mongo
from app.models.user import AdminUser
from app.services.notification import (
    create_in_app_notification,
    get_admin_notifications,
    mark_admin_notifications_read,
)
from app.services.worker_selection import reopen_event_vacancies, trigger_replacement


def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not isinstance(current_user, AdminUser):
            flash('Admin authentication required.', 'warning')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated


def generate_worker_id():
    count = mongo.db.workers.count_documents({})
    return f"CGW-{(count + 1):05d}"


def _find_worker(worker_id):
    try:
        return mongo.db.workers.find_one({'_id': ObjectId(worker_id)})
    except Exception:
        return mongo.db.workers.find_one({'worker_id': worker_id})


@admin_bp.route('/dashboard')
@admin_required
def dashboard():
    # Worker metrics
    total_workers = mongo.db.workers.count_documents({'status': {'$ne': 'archived'}})
    active_workers = mongo.db.workers.count_documents({'status': 'active'})
    available_workers = mongo.db.workers.count_documents({'status': 'active', 'availability': 'available'})
    unavailable_workers = mongo.db.workers.count_documents({'status': 'active', 'availability': {'$ne': 'available'}})
    selected_workers = mongo.db.bookings.count_documents({'status': 'invited'})
    confirmed_workers = mongo.db.bookings.count_documents({'status': {'$in': ['confirmed', 'completed']}})
    rejected_workers = mongo.db.bookings.count_documents({'status': 'rejected'})

    # Event metrics
    total_events = mongo.db.events.count_documents({'archived': {'$ne': True}})
    upcoming_events = mongo.db.events.count_documents({
        'status': {'$in': ['published', 'recruiting', 'partially_filled', 'fully_booked']}
    })
    ongoing_events = mongo.db.events.count_documents({'status': 'ongoing'})
    active_events = mongo.db.events.count_documents({
        'archived': {'$ne': True},
        'status': {'$in': ['published', 'recruiting', 'partially_filled', 'fully_booked', 'ongoing']}
    })
    completed_events = mongo.db.events.count_documents({'status': 'completed'})
    cancelled_events = mongo.db.events.count_documents({'status': 'cancelled'})

    # Working hours & financial metrics
    hours_agg = list(mongo.db.attendance.aggregate([
        {'$group': {'_id': None, 'total': {'$sum': {'$ifNull': ['$hours_worked', 0]}}}}
    ]))
    total_working_hours = round(float(hours_agg[0]['total']), 1) if hours_agg else 0.0

    sal_agg = list(mongo.db.salary.aggregate([
        {'$group': {'_id': '$status', 'total': {'$sum': '$amount'}, 'count': {'$sum': 1}}}
    ]))
    sal_map = {r['_id']: r for r in sal_agg}
    total_salary_expenditure = round(float(sal_map.get('paid', {}).get('total', 0.0)), 2)
    pending_salary_amount = round(float(sal_map.get('pending', {}).get('total', 0.0)), 2)
    pending_salaries = int(sal_map.get('pending', {}).get('count', 0))
    total_payments = int(sal_map.get('paid', {}).get('count', 0))

    stats = {
        'total_workers': total_workers,
        'active_workers': active_workers,
        'available_workers': available_workers,
        'unavailable_workers': unavailable_workers,
        'selected_workers': selected_workers,
        'confirmed_workers': confirmed_workers,
        'rejected_workers': rejected_workers,
        'total_events': total_events,
        'active_events': active_events,
        'upcoming_events': upcoming_events,
        'ongoing_events': ongoing_events,
        'completed_events': completed_events,
        'cancelled_events': cancelled_events,
        'total_working_hours': total_working_hours,
        'total_salary_expenditure': total_salary_expenditure,
        'pending_salary_amount': pending_salary_amount,
        'pending_salaries': pending_salaries,
        'total_payments': total_payments,
    }

    # Recent events & bookings
    recent_events = list(mongo.db.events.find({'archived': {'$ne': True}}).sort('created_at', -1).limit(6))
    for ev in recent_events:
        ev['confirmed_workers'] = mongo.db.bookings.count_documents({
            'event_id': ev['_id'],
            'status': {'$in': ['confirmed', 'completed']}
        })

    recent_bookings = list(mongo.db.bookings.find().sort('created_at', -1).limit(6))
    for b in recent_bookings:
        b['worker'] = mongo.db.workers.find_one({'_id': b.get('worker_id')}) or {}
        b['event'] = mongo.db.events.find_one({'_id': b.get('event_id')}) or {}

    # Chart data
    event_status_counts = {
        'upcoming': upcoming_events,
        'ongoing': ongoing_events,
        'completed': completed_events,
        'cancelled': cancelled_events,
        'draft': mongo.db.events.count_documents({'status': 'draft'}),
    }

    admin_notifications = get_admin_notifications(limit=10)

    return render_template(
        'admin/dashboard.html',
        stats=stats,
        recent_events=recent_events,
        recent_bookings=recent_bookings,
        event_status_counts=event_status_counts,
        admin_notifications=admin_notifications,
    )


@admin_bp.route('/notifications/mark-read', methods=['POST'])
@admin_required
def mark_notifications_read():
    mark_admin_notifications_read()
    flash('Admin notifications marked as read.', 'success')
    return redirect(url_for('admin.dashboard'))


@admin_bp.route('/dashboard/charts-data')
@admin_required
def dashboard_charts_data():
    """Return JSON data for Chart.js widgets on the admin dashboard."""
    from app.services.salary_service import get_salary_stats
    sal_stats = get_salary_stats()
    event_counts = {
        'Upcoming': mongo.db.events.count_documents({'status': {'$in': ['published', 'recruiting', 'partially_filled', 'fully_booked']}}),
        'Ongoing': mongo.db.events.count_documents({'status': 'ongoing'}),
        'Completed': mongo.db.events.count_documents({'status': 'completed'}),
        'Cancelled': mongo.db.events.count_documents({'status': 'cancelled'}),
        'Draft': mongo.db.events.count_documents({'status': 'draft'}),
    }
    worker_availability = {
        'Available': mongo.db.workers.count_documents({'status': 'active', 'availability': 'available'}),
        'Unavailable': mongo.db.workers.count_documents({'status': 'active', 'availability': 'unavailable'}),
        'On Leave': mongo.db.workers.count_documents({'status': 'active', 'availability': 'on_leave'}),
        'Inactive': mongo.db.workers.count_documents({'status': 'inactive'}),
    }
    return jsonify({
        'salary_by_month': sal_stats.get('by_month', []),
        'event_counts': event_counts,
        'worker_availability': worker_availability,
    })


@admin_bp.route('/workers')
@admin_required
def list_workers():
    page = max(1, int(request.args.get('page', 1) or 1))
    per_page = 20
    q = request.args.get('q', '').strip()
    skill_filter = request.args.get('skill', '').strip()
    city_filter = request.args.get('city', '').strip()
    status_filter = request.args.get('status', '').strip()
    availability_filter = request.args.get('availability', '').strip()

    query = {'status': {'$ne': 'archived'}}
    if q:
        query['$or'] = [
            {'full_name': {'$regex': q, '$options': 'i'}},
            {'phone': {'$regex': q, '$options': 'i'}},
            {'worker_id': {'$regex': q, '$options': 'i'}},
        ]
    if skill_filter:
        query['skills'] = {'$in': [skill_filter]}
    if city_filter:
        query['city'] = city_filter
    if status_filter == 'archived':
        query['status'] = 'archived'
    elif status_filter:
        query['status'] = status_filter
    if availability_filter:
        query['availability'] = availability_filter

    total_count = mongo.db.workers.count_documents(query)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    skip = (page - 1) * per_page

    workers = list(mongo.db.workers.find(query).sort('created_at', -1).skip(skip).limit(per_page))
    cities = sorted([c for c in mongo.db.workers.distinct('city') if c])
    all_skills = sorted([s for s in mongo.db.workers.distinct('skills') if s])

    filters = {
        'q': q,
        'skill': skill_filter,
        'city': city_filter,
        'status': status_filter,
        'availability': availability_filter,
        'page': page,
        'total_pages': total_pages,
        'total_count': total_count,
    }

    return render_template(
        'admin/workers/list.html',
        workers=workers,
        filters=filters,
        cities=cities,
        skills=all_skills,
    )


@admin_bp.route('/workers/add', methods=['GET', 'POST'])
@admin_required
def add_worker():
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        whatsapp = request.form.get('whatsapp', '').strip() or phone
        city = request.form.get('city', '').strip()
        address = request.form.get('address', '').strip()
        skills_raw = request.form.get('skills', '')
        skills = [s.strip() for s in skills_raw.split(',') if s.strip()]
        experience = request.form.get('experience', '1 year').strip()
        daily_salary = float(request.form.get('daily_salary', 0) or 0)
        hourly_salary = float(request.form.get('hourly_salary', 0) or 0)
        salary_type = request.form.get('salary_type', 'daily')
        bank_account_number = request.form.get('bank_account_number', '').strip()
        upi_id = request.form.get('upi_id', '').strip()
        status = request.form.get('status', 'active')
        availability = request.form.get('availability', 'available')
        password = request.form.get('password', 'Worker@123') or 'Worker@123'

        if not full_name or not email or not phone:
            flash('Full name, email, and phone are required.', 'danger')
            return render_template('admin/workers/add.html')

        if mongo.db.workers.find_one({'email': email}):
            flash(f'Worker with email {email} already exists.', 'danger')
            return render_template('admin/workers/add.html')
        if mongo.db.workers.find_one({'phone': phone}):
            flash(f'Worker with phone {phone} already exists.', 'danger')
            return render_template('admin/workers/add.html')

        worker_id = generate_worker_id()
        now = datetime.utcnow()
        new_worker = {
            'worker_id': worker_id,
            'full_name': full_name,
            'email': email,
            'phone': phone,
            'whatsapp': whatsapp,
            'city': city,
            'preferred_location': city,
            'address': address,
            'skills': skills,
            'experience': experience,
            'daily_salary': daily_salary,
            'daily_salary_expectation': daily_salary,
            'hourly_salary': hourly_salary,
            'salary_type': salary_type,
            'bank_account_number': bank_account_number,
            'upi_id': upi_id,
            'status': status,
            'availability': availability,
            'profile_picture': None,
            'password_hash': generate_password_hash(password),
            'joining_date': now,
            'total_events': 0,
            'total_hours': 0,
            'total_earnings': 0.0,
            'created_at': now,
            'updated_at': now,
        }

        res = mongo.db.workers.insert_one(new_worker)
        flash(f'Worker {full_name} ({worker_id}) added successfully!', 'success')
        return redirect(url_for('admin.worker_detail', worker_id=str(res.inserted_id)))

    return render_template('admin/workers/add.html')


@admin_bp.route('/workers/<worker_id>')
@admin_required
def worker_detail(worker_id):
    worker = _find_worker(worker_id)
    if not worker:
        flash('Worker not found.', 'warning')
        return redirect(url_for('admin.list_workers'))

    bookings = list(mongo.db.bookings.find({'worker_id': worker['_id']}).sort('created_at', -1))
    for b in bookings:
        b['event'] = mongo.db.events.find_one({'_id': b.get('event_id')}) or {}

    attendance_records = list(mongo.db.attendance.find({'worker_id': worker['_id']}).sort('checkin_time', -1))
    for a in attendance_records:
        a['event'] = mongo.db.events.find_one({'_id': a.get('event_id')}) or {}

    salary_records = list(mongo.db.salary.find({'worker_id': worker['_id']}).sort('created_at', -1))
    for s in salary_records:
        s['event'] = mongo.db.events.find_one({'_id': s.get('event_id')}) or {}

    total_earnings = sum(float(s.get('amount', 0)) for s in salary_records if s.get('status') == 'paid')
    pending_earnings = sum(float(s.get('amount', 0)) for s in salary_records if s.get('status') == 'pending')

    return render_template(
        'admin/workers/detail.html',
        worker=worker,
        bookings=bookings,
        attendance_records=attendance_records,
        salary_records=salary_records,
        total_earnings=total_earnings,
        pending_earnings=pending_earnings,
    )


@admin_bp.route('/workers/<worker_id>/edit', methods=['GET', 'POST'])
@admin_required
def edit_worker(worker_id):
    worker = _find_worker(worker_id)
    if not worker:
        flash('Worker not found.', 'warning')
        return redirect(url_for('admin.list_workers'))

    if request.method == 'POST':
        if request.form.get('_toggle_only') == '1':
            new_status = request.form.get('status', 'active')
            mongo.db.workers.update_one(
                {'_id': worker['_id']},
                {'$set': {'status': new_status, 'updated_at': datetime.utcnow()}}
            )
            flash(f"Worker {worker.get('full_name')} status changed to {new_status}.", 'success')
            return redirect(request.referrer or url_for('admin.list_workers'))

        full_name = request.form.get('full_name', worker.get('full_name', '')).strip()
        email = request.form.get('email', worker.get('email', '')).strip().lower()
        phone = request.form.get('phone', worker.get('phone', '')).strip()
        whatsapp = request.form.get('whatsapp', worker.get('whatsapp', phone)).strip()
        city = request.form.get('city', worker.get('city', '')).strip()
        address = request.form.get('address', worker.get('address', '')).strip()
        skills_raw = request.form.get('skills', '')
        skills = [s.strip() for s in skills_raw.split(',') if s.strip()]
        experience = request.form.get('experience', worker.get('experience', ''))
        daily_salary = float(request.form.get('daily_salary', worker.get('daily_salary', 0)) or 0)
        hourly_salary = float(request.form.get('hourly_salary', worker.get('hourly_salary', 0)) or 0)
        salary_type = request.form.get('salary_type', worker.get('salary_type', 'daily'))
        bank_account_number = request.form.get('bank_account_number', worker.get('bank_account_number', '')).strip()
        upi_id = request.form.get('upi_id', worker.get('upi_id', '')).strip()
        status = request.form.get('status', worker.get('status', 'active'))
        availability = request.form.get('availability', worker.get('availability', 'available'))

        update_data = {
            'full_name': full_name,
            'email': email,
            'phone': phone,
            'whatsapp': whatsapp,
            'city': city,
            'address': address,
            'skills': skills,
            'experience': experience,
            'daily_salary': daily_salary,
            'daily_salary_expectation': daily_salary,
            'hourly_salary': hourly_salary,
            'salary_type': salary_type,
            'bank_account_number': bank_account_number,
            'upi_id': upi_id,
            'status': status,
            'availability': availability,
            'updated_at': datetime.utcnow(),
        }

        mongo.db.workers.update_one({'_id': worker['_id']}, {'$set': update_data})
        flash(f'Worker {full_name} updated successfully!', 'success')
        return redirect(url_for('admin.worker_detail', worker_id=str(worker['_id'])))

    return render_template('admin/workers/edit.html', worker=worker)


@admin_bp.route('/workers/<worker_id>/archive', methods=['POST'])
@admin_required
def archive_worker(worker_id):
    worker = _find_worker(worker_id)
    if not worker:
        flash('Worker not found.', 'warning')
        return redirect(url_for('admin.list_workers'))

    mongo.db.workers.update_one(
        {'_id': worker['_id']},
        {'$set': {'status': 'archived', 'availability': 'unavailable', 'updated_at': datetime.utcnow()}}
    )
    flash(f"Worker {worker.get('full_name')} archived.", 'info')
    return redirect(url_for('admin.list_workers'))


@admin_bp.route('/events/<event_id>/workers/<worker_id>/remove', methods=['POST'])
@admin_required
def remove_event_worker(event_id, worker_id):
    try:
        ev_oid = ObjectId(event_id)
        wk_oid = ObjectId(worker_id)
    except Exception:
        flash('Invalid event or worker ID.', 'danger')
        return redirect(url_for('events.list_events'))

    mongo.db.bookings.update_one(
        {'event_id': ev_oid, 'worker_id': wk_oid},
        {'$set': {'status': 'cancelled', 'updated_at': datetime.utcnow()}}
    )
    confirmed = mongo.db.bookings.count_documents({'event_id': ev_oid, 'status': {'$in': ['confirmed', 'completed']}})
    new_status = 'partially_filled' if confirmed > 0 else 'published'
    mongo.db.events.update_one(
        {'_id': ev_oid},
        {'$set': {'confirmed_workers': confirmed, 'status': new_status, 'updated_at': datetime.utcnow()}}
    )
    event = mongo.db.events.find_one({'_id': ev_oid}) or {}
    create_in_app_notification(
        worker_id=wk_oid,
        notif_type='booking_removed',
        title=f"Removed from Event: {event.get('name', 'Event')}",
        message=f"Admin removed your assignment for '{event.get('name', 'Event')}'.",
        event_id=ev_oid,
    )
    reopen_event_vacancies(ev_oid)
    flash('Worker removed from event, slot reopened, and available workers notified.', 'info')
    return redirect(url_for('events.event_detail', event_id=event_id))


@admin_bp.route('/settings', methods=['GET', 'POST'])
@admin_required
def settings():
    from app.services.notification import get_whatsapp_config

    doc = mongo.db.settings.find_one({'key': 'system'}) or {
        'key': 'system',
        'company_name': 'Catering Guys Connect',
        'default_wave_multiplier': 1.5,
        'default_selection_radius_km': 25,
        'whatsapp_enabled': False,
        'whatsapp_api_token': '',
        'whatsapp_phone_number_id': '',
        'whatsapp_default_country_code': '91',
        'whatsapp_template_name': 'hello_world',
        'auto_salary_on_complete': True,
    }
    if request.method == 'POST':
        new_token = request.form.get('whatsapp_api_token', '').strip()
        updates = {
            'key': 'system',
            'company_name': request.form.get('company_name', 'Catering Guys Connect').strip(),
            'default_wave_multiplier': float(request.form.get('default_wave_multiplier', 1.5) or 1.5),
            'default_selection_radius_km': float(request.form.get('default_selection_radius_km', 25) or 25),
            'whatsapp_enabled': request.form.get('whatsapp_enabled') == 'on',
            'whatsapp_phone_number_id': request.form.get('whatsapp_phone_number_id', '').strip(),
            'whatsapp_default_country_code': request.form.get('whatsapp_default_country_code', '91').strip() or '91',
            'whatsapp_template_name': request.form.get('whatsapp_template_name', 'hello_world').strip() or 'hello_world',
            'auto_salary_on_complete': request.form.get('auto_salary_on_complete') == 'on',
            'updated_at': datetime.utcnow(),
        }
        if new_token:
            updates['whatsapp_api_token'] = new_token
        elif doc.get('whatsapp_api_token'):
            updates['whatsapp_api_token'] = doc.get('whatsapp_api_token')

        mongo.db.settings.update_one({'key': 'system'}, {'$set': updates}, upsert=True)
        flash('System settings saved.', 'success')
        return redirect(url_for('admin.settings'))

    wa_config = get_whatsapp_config()
    wa_logs = list(mongo.db.whatsapp_logs.find().sort('created_at', -1).limit(5))
    return render_template('admin/settings.html', settings=doc, wa_config=wa_config, wa_logs=wa_logs)


@admin_bp.route('/settings/test-whatsapp', methods=['POST'])
@admin_required
def test_whatsapp():
    from app.services.notification import send_whatsapp_detailed

    phone = request.form.get('test_phone', '').strip()
    message = request.form.get(
        'test_message',
        'Test notification from Catering Guys Connect! Your WhatsApp integration is working.',
    ).strip()

    if not phone:
        flash('Please enter a mobile number to send the test WhatsApp message.', 'warning')
        return redirect(url_for('admin.settings'))

    ok, detail = send_whatsapp_detailed(phone, message)
    flash(detail, 'success' if ok else 'danger')
    return redirect(url_for('admin.settings'))

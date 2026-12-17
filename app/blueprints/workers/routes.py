import os
import uuid
from datetime import datetime

from bson import ObjectId
from flask import (current_app, flash, jsonify, redirect, render_template,
                   request, url_for)
from flask_login import current_user, login_required

from app.blueprints.workers import workers_bp
from app.extensions import mongo
from app.models.worker import WorkerUser
from app.services.worker_selection import (
    accept_event_for_worker,
    handle_booking_response,
    reject_event_for_worker,
    withdraw_event_for_worker,
)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def _allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _save_profile_picture(file):
    ext = file.filename.rsplit('.', 1)[1].lower()
    filename = f"worker_{uuid.uuid4().hex}.{ext}"
    upload_folder = current_app.config.get(
        'UPLOAD_FOLDER', os.path.join('app', 'static', 'uploads', 'profiles')
    )
    os.makedirs(upload_folder, exist_ok=True)
    file.save(os.path.join(upload_folder, filename))
    return filename


def _require_worker():
    """Return True if logged-in user is a WorkerUser, else False."""
    return current_user.is_authenticated and isinstance(current_user, WorkerUser)


def _redirect_non_worker():
    from app.models.user import AdminUser
    flash('Access restricted to workers.', 'warning')
    if isinstance(current_user, AdminUser):
        return redirect(url_for('admin.dashboard'))
    return redirect(url_for('worker_auth.login'))


def _get_worker_stats(worker_id):
    accepted_count = mongo.db.bookings.count_documents({
        'worker_id': worker_id,
        'status': {'$in': ['confirmed', 'completed']},
    })
    completed_count = mongo.db.bookings.count_documents({
        'worker_id': worker_id,
        'status': 'completed',
    })
    rejected_count = mongo.db.bookings.count_documents({
        'worker_id': worker_id,
        'status': 'rejected',
    })
    unread_notifications = mongo.db.notifications.count_documents({
        'worker_id': worker_id,
        'target_role': {'$ne': 'admin'},
        'status': 'unread',
    })
    paid_salaries = list(mongo.db.salary.find({'worker_id': worker_id, 'status': 'paid'}))
    pending_salaries = list(mongo.db.salary.find({'worker_id': worker_id, 'status': 'pending'}))
    return {
        'accepted_count': accepted_count,
        'completed_jobs': completed_count,
        'rejected_count': rejected_count,
        'unread_notifications': unread_notifications,
        'total_earnings': sum(float(r.get('amount', 0)) for r in paid_salaries),
        'pending_earnings': sum(float(r.get('amount', 0)) for r in pending_salaries),
    }


# ---------------------------------------------------------------------------
# WORKER HOME — ZOMATO-STYLE AVAILABLE EVENTS FEED
# ---------------------------------------------------------------------------

@workers_bp.route('/dashboard')
@login_required
def dashboard():
    if not _require_worker():
        return _redirect_non_worker()

    worker_id = ObjectId(current_user.id)
    worker_data = mongo.db.workers.find_one({'_id': worker_id})

    q = request.args.get('q', '').strip()
    location_filter = request.args.get('location', '').strip()

    # Exclude events this worker already responded to (accepted, rejected, withdrawn)
    responded_bookings = list(mongo.db.bookings.find({
        'worker_id': worker_id,
        'status': {'$in': ['confirmed', 'completed', 'rejected', 'withdrawn']},
    }))
    responded_event_ids = [b['event_id'] for b in responded_bookings]

    query = {
        'archived': {'$ne': True},
        'status': {'$in': ['published', 'recruiting', 'partially_filled', 'fully_booked']},
        '_id': {'$nin': responded_event_ids},
    }
    if q:
        query['$or'] = [
            {'name': {'$regex': q, '$options': 'i'}},
            {'description': {'$regex': q, '$options': 'i'}},
            {'location': {'$regex': q, '$options': 'i'}},
        ]
    if location_filter:
        query['location'] = {'$regex': location_filter, '$options': 'i'}

    available_events = list(mongo.db.events.find(query).sort([('date', 1), ('created_at', -1)]))
    for ev in available_events:
        ev['accepted_count'] = mongo.db.bookings.count_documents({
            'event_id': ev['_id'],
            'status': {'$in': ['confirmed', 'completed']},
        })

    # Distinct locations for filter dropdown
    locations = sorted({
        loc.strip()
        for loc in mongo.db.events.distinct('location', {
            'archived': {'$ne': True},
            'status': {'$in': ['published', 'recruiting', 'partially_filled', 'fully_booked']},
        })
        if loc and str(loc).strip()
    })

    stats = _get_worker_stats(worker_id)

    return render_template(
        'worker/dashboard.html',
        worker=worker_data,
        available_events=available_events,
        locations=locations,
        q=q,
        location_filter=location_filter,
        stats=stats,
    )


# ---------------------------------------------------------------------------
# ACCEPT / REJECT / WITHDRAW EVENT ACTIONS
# ---------------------------------------------------------------------------

@workers_bp.route('/events/<event_id>/accept', methods=['POST'])
@login_required
def accept_event(event_id):
    if not _require_worker():
        return _redirect_non_worker()

    ok, msg = accept_event_for_worker(event_id, current_user.id)
    flash(msg, 'success' if ok else 'danger')
    return redirect(url_for('workers.accepted_events') if ok else url_for('workers.dashboard'))


@workers_bp.route('/events/<event_id>/reject', methods=['POST'])
@login_required
def reject_event(event_id):
    if not _require_worker():
        return _redirect_non_worker()

    reason = request.form.get('reason', '').strip()
    ok, msg = reject_event_for_worker(event_id, current_user.id, reason=reason)
    flash(msg, 'info' if ok else 'danger')
    return redirect(url_for('workers.dashboard'))


@workers_bp.route('/events/<event_id>/withdraw', methods=['POST'])
@login_required
def withdraw_event(event_id):
    if not _require_worker():
        return _redirect_non_worker()

    reason = request.form.get('reason', '').strip()
    ok, msg = withdraw_event_for_worker(event_id, current_user.id, reason=reason)
    flash(msg, 'info' if ok else 'danger')
    return redirect(url_for('workers.accepted_events'))


# ---------------------------------------------------------------------------
# MY ACCEPTED EVENTS & MY REJECTED EVENTS
# ---------------------------------------------------------------------------

@workers_bp.route('/accepted')
@login_required
def accepted_events():
    if not _require_worker():
        return _redirect_non_worker()

    worker_id = ObjectId(current_user.id)
    bookings = list(mongo.db.bookings.find({
        'worker_id': worker_id,
        'status': {'$in': ['confirmed', 'completed']},
    }).sort('confirmed_at', -1))

    accepted_list = []
    for b in bookings:
        event = mongo.db.events.find_one({'_id': b['event_id']})
        if not event:
            continue
        attendance = mongo.db.attendance.find_one({
            'worker_id': worker_id,
            'event_id': b['event_id'],
        })
        salary_rec = mongo.db.salary.find_one({
            'worker_id': worker_id,
            'event_id': b['event_id'],
        })
        event['accepted_count'] = mongo.db.bookings.count_documents({
            'event_id': event['_id'],
            'status': {'$in': ['confirmed', 'completed']},
        })
        accepted_list.append({
            'booking': b,
            'event': event,
            'attendance': attendance,
            'salary': salary_rec,
        })

    stats = _get_worker_stats(worker_id)
    return render_template('worker/accepted.html', accepted_list=accepted_list, stats=stats)


@workers_bp.route('/rejected')
@login_required
def rejected_events():
    if not _require_worker():
        return _redirect_non_worker()

    worker_id = ObjectId(current_user.id)
    bookings = list(mongo.db.bookings.find({
        'worker_id': worker_id,
        'status': 'rejected',
    }).sort('rejected_at', -1))

    rejected_list = []
    for b in bookings:
        event = mongo.db.events.find_one({'_id': b['event_id']})
        if event:
            rejected_list.append({'booking': b, 'event': event})

    return render_template('worker/rejected.html', rejected_list=rejected_list)


# ---------------------------------------------------------------------------
# LEGACY JOB HISTORY & ATTENDANCE ROUTES (kept for compatibility)
# ---------------------------------------------------------------------------

@workers_bp.route('/jobs')
@login_required
def jobs():
    if not _require_worker():
        return _redirect_non_worker()

    worker_id = ObjectId(current_user.id)
    all_bookings = list(mongo.db.bookings.find(
        {'worker_id': worker_id}
    ).sort('created_at', -1))

    job_list = []
    for booking in all_bookings:
        event = mongo.db.events.find_one({'_id': booking['event_id']})
        salary_record = mongo.db.salary.find_one({
            'worker_id': worker_id,
            'event_id': booking['event_id']
        })
        job_list.append({
            'booking': booking,
            'event': event,
            'salary': salary_record,
        })

    return render_template('worker/jobs.html', job_list=job_list)


@workers_bp.route('/attendance')
@login_required
def attendance():
    if not _require_worker():
        return _redirect_non_worker()

    worker_id = ObjectId(current_user.id)
    records = list(mongo.db.attendance.find(
        {'worker_id': worker_id}
    ).sort('checkin_time', -1))

    for rec in records:
        event = mongo.db.events.find_one({'_id': rec.get('event_id')})
        rec['event'] = event

    return render_template('worker/attendance.html', records=records)


# ---------------------------------------------------------------------------
# NOTIFICATIONS
# ---------------------------------------------------------------------------

@workers_bp.route('/notifications')
@login_required
def notifications():
    if not _require_worker():
        return _redirect_non_worker()

    worker_id = ObjectId(current_user.id)
    notifs = list(mongo.db.notifications.find({
        'worker_id': worker_id,
        'target_role': {'$ne': 'admin'},
    }).sort('created_at', -1))

    return render_template('worker/notifications.html', notifications=notifs)


@workers_bp.route('/notifications/mark-read', methods=['POST'])
@login_required
def mark_notifications_read():
    if not _require_worker():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    worker_id = ObjectId(current_user.id)
    mongo.db.notifications.update_many(
        {'worker_id': worker_id, 'target_role': {'$ne': 'admin'}, 'status': 'unread'},
        {'$set': {'read': True, 'status': 'read', 'read_at': datetime.utcnow()}}
    )
    flash('All notifications marked as read.', 'success')
    return redirect(url_for('workers.notifications'))


# ---------------------------------------------------------------------------
# PROFILE
# ---------------------------------------------------------------------------

@workers_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if not _require_worker():
        return _redirect_non_worker()

    worker_id = ObjectId(current_user.id)
    worker_data = mongo.db.workers.find_one({'_id': worker_id})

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
                request.form.get('daily_salary_expectation',
                                 worker_data.get('daily_salary_expectation', 0))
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
        mongo.db.workers.update_one({'_id': worker_id}, {'$set': updates})
        flash('Profile updated successfully!', 'success')
        worker_data = mongo.db.workers.find_one({'_id': worker_id})

    return render_template('worker/profile.html', worker=worker_data)


# ---------------------------------------------------------------------------
# LEGACY BOOKING-ID ROUTES (kept for backward compatibility)
# ---------------------------------------------------------------------------

@workers_bp.route('/jobs/<booking_id>/accept', methods=['POST'])
@login_required
def accept_job(booking_id):
    if not _require_worker():
        return _redirect_non_worker()

    try:
        booking = mongo.db.bookings.find_one({'_id': ObjectId(booking_id)})
    except Exception:
        flash('Invalid booking.', 'danger')
        return redirect(url_for('workers.dashboard'))

    if not booking or booking.get('worker_id') != ObjectId(current_user.id):
        flash('Booking not found or unauthorised.', 'danger')
        return redirect(url_for('workers.dashboard'))

    success, message = handle_booking_response(booking_id, 'confirmed')
    flash(message, 'success' if success else 'danger')
    return redirect(url_for('workers.accepted_events') if success else url_for('workers.dashboard'))


@workers_bp.route('/jobs/<booking_id>/reject', methods=['POST'])
@login_required
def reject_job(booking_id):
    if not _require_worker():
        return _redirect_non_worker()

    try:
        booking = mongo.db.bookings.find_one({'_id': ObjectId(booking_id)})
    except Exception:
        flash('Invalid booking.', 'danger')
        return redirect(url_for('workers.dashboard'))

    if not booking or booking.get('worker_id') != ObjectId(current_user.id):
        flash('Booking not found or unauthorised.', 'danger')
        return redirect(url_for('workers.dashboard'))

    reason = request.form.get('reason', '')
    success, message = handle_booking_response(booking_id, 'rejected', reason=reason)
    flash(message, 'info' if success else 'danger')
    return redirect(url_for('workers.dashboard'))


@workers_bp.route('/jobs/<booking_id>/withdraw', methods=['POST'])
@login_required
def withdraw_job(booking_id):
    if not _require_worker():
        return _redirect_non_worker()

    try:
        booking = mongo.db.bookings.find_one({'_id': ObjectId(booking_id)})
    except Exception:
        flash('Invalid booking.', 'danger')
        return redirect(url_for('workers.accepted_events'))

    if not booking or booking.get('worker_id') != ObjectId(current_user.id):
        flash('Booking not found or unauthorised.', 'danger')
        return redirect(url_for('workers.accepted_events'))

    reason = request.form.get('reason', '').strip()
    ok, msg = withdraw_event_for_worker(booking['event_id'], current_user.id, reason=reason)
    flash(msg, 'info' if ok else 'danger')
    return redirect(url_for('workers.accepted_events'))

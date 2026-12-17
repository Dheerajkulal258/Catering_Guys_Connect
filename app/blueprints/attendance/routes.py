from datetime import datetime

from bson import ObjectId
from flask import (flash, jsonify, redirect, render_template, request,
                   session, url_for)
from flask_login import current_user, login_required

from app.blueprints.attendance import attendance_bp
from app.extensions import mongo
from app.models.worker import WorkerUser


def _require_worker():
    return current_user.is_authenticated and isinstance(current_user, WorkerUser)


def _require_admin():
    from app.models.user import AdminUser
    return current_user.is_authenticated and isinstance(current_user, AdminUser)


# ---------------------------------------------------------------------------
# QR SCAN LANDING PAGE
# ---------------------------------------------------------------------------

@attendance_bp.route('/scan/<event_id>')
def scan(event_id):
    """QR code scan landing page — public so it can be scanned from phone."""
    try:
        event = mongo.db.events.find_one({'_id': ObjectId(event_id)})
    except Exception:
        return render_template('errors/404.html'), 404

    if not event:
        return render_template('errors/404.html'), 404

    # Check if current worker already has a record
    existing = None
    if current_user.is_authenticated and _require_worker():
        existing = mongo.db.attendance.find_one({
            'worker_id': ObjectId(current_user.id),
            'event_id': ObjectId(event_id),
        })

    return render_template(
        'attendance/scan.html',
        event=event,
        event_id=event_id,
        existing=existing,
    )


# ---------------------------------------------------------------------------
# CHECK IN
# ---------------------------------------------------------------------------

@attendance_bp.route('/checkin', methods=['POST'])
@login_required
def checkin():
    if not _require_worker():
        flash('Only workers can check in.', 'danger')
        return redirect(url_for('worker_auth.login'))

    event_id_str = request.form.get('event_id', '').strip()
    if not event_id_str:
        flash('Event ID is required.', 'danger')
        return redirect(url_for('workers.dashboard'))

    try:
        event_obj_id = ObjectId(event_id_str)
    except Exception:
        flash('Invalid event ID.', 'danger')
        return redirect(url_for('workers.dashboard'))

    worker_obj_id = ObjectId(current_user.id)

    # Verify worker is confirmed for this event
    booking = mongo.db.bookings.find_one({
        'worker_id': worker_obj_id,
        'event_id': event_obj_id,
        'status': 'confirmed',
    })
    if not booking:
        flash('You are not confirmed for this event.', 'danger')
        return redirect(url_for('attendance.scan', event_id=event_id_str))

    # Idempotency — don't double check-in
    existing = mongo.db.attendance.find_one({
        'worker_id': worker_obj_id,
        'event_id': event_obj_id,
    })
    if existing:
        if existing.get('checkin_time'):
            flash('You have already checked in for this event.', 'info')
            return redirect(url_for('attendance.scan', event_id=event_id_str))

    now = datetime.utcnow()
    attendance_doc = {
        'worker_id': worker_obj_id,
        'event_id': event_obj_id,
        'booking_id': booking['_id'],
        'checkin_time': now,
        'checkout_time': None,
        'hours_worked': None,
        'status': 'present',
        'override_by_admin': False,
        'notes': '',
        'created_at': now,
        'updated_at': now,
    }
    mongo.db.attendance.insert_one(attendance_doc)
    flash('Check-in successful! Have a great shift.', 'success')
    return redirect(url_for('attendance.scan', event_id=event_id_str))


# ---------------------------------------------------------------------------
# CHECK OUT
# ---------------------------------------------------------------------------

@attendance_bp.route('/checkout', methods=['POST'])
@login_required
def checkout():
    if not _require_worker():
        flash('Only workers can check out.', 'danger')
        return redirect(url_for('worker_auth.login'))

    event_id_str = request.form.get('event_id', '').strip()
    try:
        event_obj_id = ObjectId(event_id_str)
    except Exception:
        flash('Invalid event ID.', 'danger')
        return redirect(url_for('workers.dashboard'))

    worker_obj_id = ObjectId(current_user.id)

    record = mongo.db.attendance.find_one({
        'worker_id': worker_obj_id,
        'event_id': event_obj_id,
    })

    if not record:
        flash('You have not checked in for this event yet.', 'warning')
        return redirect(url_for('attendance.scan', event_id=event_id_str))

    if record.get('checkout_time'):
        flash('You have already checked out for this event.', 'info')
        return redirect(url_for('attendance.scan', event_id=event_id_str))

    now = datetime.utcnow()
    checkin_time = record['checkin_time']
    delta = now - checkin_time
    hours_worked = round(delta.total_seconds() / 3600, 2)

    # Determine status
    status = 'present'
    if hours_worked < 4:
        status = 'partial'

    mongo.db.attendance.update_one(
        {'_id': record['_id']},
        {'$set': {
            'checkout_time': now,
            'hours_worked': hours_worked,
            'status': status,
            'updated_at': now,
        }}
    )

    # Update booking status to completed if checked out
    mongo.db.bookings.update_one(
        {'_id': record.get('booking_id')},
        {'$set': {'status': 'completed', 'updated_at': now}}
    )

    flash(f'Check-out successful! Hours worked: {hours_worked:.2f}h', 'success')
    return redirect(url_for('attendance.scan', event_id=event_id_str))


# ---------------------------------------------------------------------------
# ADMIN — ATTENDANCE OVERVIEW
# ---------------------------------------------------------------------------

@attendance_bp.route('/admin')
@login_required
def admin_attendance():
    if not _require_admin():
        flash('Admin access required.', 'danger')
        return redirect(url_for('auth.login'))

    events = list(mongo.db.events.find(
        {'status': {'$ne': 'draft'}}
    ).sort('date', -1).limit(50))

    event_rows = []
    for ev in events:
        confirmed_count = mongo.db.bookings.count_documents({
            'event_id': ev['_id'],
            'status': {'$in': ['confirmed', 'completed']}
        })
        present_count = mongo.db.attendance.count_documents({
            'event_id': ev['_id'],
            'status': {'$in': ['present', 'partial']}
        })
        event_rows.append({
            'event': ev,
            'confirmed_count': confirmed_count,
            'present_count': present_count,
        })

    return render_template('admin/attendance/overview.html', event_rows=event_rows)


# ---------------------------------------------------------------------------
# ADMIN — EVENT ATTENDANCE VIEW
# ---------------------------------------------------------------------------

@attendance_bp.route('/admin/<event_id>')
@login_required
def admin_event_attendance(event_id):
    if not _require_admin():
        flash('Admin access required.', 'danger')
        return redirect(url_for('auth.login'))

    try:
        event = mongo.db.events.find_one({'_id': ObjectId(event_id)})
    except Exception:
        return render_template('errors/404.html'), 404

    if not event:
        return render_template('errors/404.html'), 404

    # All confirmed bookings for this event
    confirmed_bookings = list(mongo.db.bookings.find({
        'event_id': ObjectId(event_id),
        'status': {'$in': ['confirmed', 'completed']},
    }))

    attendance_rows = []
    for booking in confirmed_bookings:
        worker = mongo.db.workers.find_one({'_id': booking['worker_id']})
        att_record = mongo.db.attendance.find_one({
            'worker_id': booking['worker_id'],
            'event_id': ObjectId(event_id),
        })
        attendance_rows.append({
            'booking': booking,
            'worker': worker,
            'attendance': att_record,
        })

    return render_template(
        'admin/attendance/event_attendance.html',
        event=event,
        attendance_rows=attendance_rows,
    )


# ---------------------------------------------------------------------------
# ADMIN — OVERRIDE ATTENDANCE
# ---------------------------------------------------------------------------

@attendance_bp.route('/admin/<event_id>/<worker_id>/override', methods=['POST'])
@login_required
def admin_override_attendance(event_id, worker_id):
    if not _require_admin():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    try:
        event_obj_id = ObjectId(event_id)
        worker_obj_id = ObjectId(worker_id)
    except Exception:
        return jsonify({'success': False, 'message': 'Invalid IDs'}), 400

    action = request.form.get('action', 'mark_present')   # mark_present | mark_absent
    notes = request.form.get('notes', '')
    admin_id_str = str(current_user.id)

    now = datetime.utcnow()

    if action == 'mark_present':
        checkin_str = request.form.get('checkin_time', '')
        checkout_str = request.form.get('checkout_time', '')
        checkin_time = None
        checkout_time = None
        hours_worked = None

        try:
            if checkin_str:
                checkin_time = datetime.fromisoformat(checkin_str)
            if checkout_str:
                checkout_time = datetime.fromisoformat(checkout_str)
            if checkin_time and checkout_time:
                hours_worked = round(
                    (checkout_time - checkin_time).total_seconds() / 3600, 2
                )
        except ValueError:
            pass

        existing = mongo.db.attendance.find_one({
            'worker_id': worker_obj_id,
            'event_id': event_obj_id,
        })

        if existing:
            mongo.db.attendance.update_one(
                {'_id': existing['_id']},
                {'$set': {
                    'checkin_time': checkin_time or existing.get('checkin_time'),
                    'checkout_time': checkout_time,
                    'hours_worked': hours_worked,
                    'status': 'present',
                    'override_by_admin': True,
                    'admin_id': admin_id_str,
                    'notes': notes,
                    'updated_at': now,
                }}
            )
        else:
            mongo.db.attendance.insert_one({
                'worker_id': worker_obj_id,
                'event_id': event_obj_id,
                'checkin_time': checkin_time,
                'checkout_time': checkout_time,
                'hours_worked': hours_worked,
                'status': 'present',
                'override_by_admin': True,
                'admin_id': admin_id_str,
                'notes': notes,
                'created_at': now,
                'updated_at': now,
            })

    elif action == 'mark_absent':
        existing = mongo.db.attendance.find_one({
            'worker_id': worker_obj_id,
            'event_id': event_obj_id,
        })
        if existing:
            mongo.db.attendance.update_one(
                {'_id': existing['_id']},
                {'$set': {
                    'status': 'absent',
                    'override_by_admin': True,
                    'admin_id': admin_id_str,
                    'notes': notes,
                    'updated_at': now,
                }}
            )
        else:
            mongo.db.attendance.insert_one({
                'worker_id': worker_obj_id,
                'event_id': event_obj_id,
                'checkin_time': None,
                'checkout_time': None,
                'hours_worked': 0,
                'status': 'absent',
                'override_by_admin': True,
                'admin_id': admin_id_str,
                'notes': notes,
                'created_at': now,
                'updated_at': now,
            })

    flash('Attendance record updated.', 'success')
    return redirect(url_for('attendance.admin_event_attendance', event_id=event_id))

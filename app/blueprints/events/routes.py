import os
import uuid
from datetime import datetime

from bson import ObjectId
from flask import flash, jsonify, redirect, render_template, request, url_for

from app.blueprints.admin.routes import admin_required
from app.blueprints.events import events_bp
from app.extensions import mongo, socketio
from app.services.notification import notify_all_active_workers
from app.services.qr_service import generate_event_qr
from app.services.salary_service import calculate_event_salary
from app.services.worker_selection import publish_event_to_workers, reopen_event_vacancies

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def _generate_event_code():
    count = mongo.db.events.count_documents({})
    return f"CGE-{(count + 1):05d}"


def _find_event(event_id):
    try:
        return mongo.db.events.find_one({'_id': ObjectId(event_id)})
    except Exception:
        return mongo.db.events.find_one({'event_id': event_id})


def _save_event_image(file):
    if not file or not file.filename or '.' not in file.filename:
        return None
    ext = file.filename.rsplit('.', 1)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return None
    filename = f"event_{uuid.uuid4().hex}.{ext}"
    folder = os.path.join('app', 'static', 'uploads', 'events')
    os.makedirs(folder, exist_ok=True)
    file.save(os.path.join(folder, filename))
    return f"uploads/events/{filename}"


@events_bp.route('/')
@admin_required
def list_events():
    page = max(1, int(request.args.get('page', 1) or 1))
    per_page = 15
    status_filter = request.args.get('status', '').strip()
    date_from = request.args.get('date_from', '').strip()
    date_to = request.args.get('date_to', '').strip()

    query = {'archived': {'$ne': True}}
    if status_filter == 'archived':
        query = {'archived': True}
    elif status_filter:
        query['status'] = status_filter

    if date_from or date_to:
        date_q = {}
        if date_from:
            date_q['$gte'] = date_from
        if date_to:
            date_q['$lte'] = date_to
        query['date'] = date_q

    total_count = mongo.db.events.count_documents(query)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    skip = (page - 1) * per_page

    events = list(mongo.db.events.find(query).sort('created_at', -1).skip(skip).limit(per_page))
    for ev in events:
        ev['confirmed_workers'] = mongo.db.bookings.count_documents({
            'event_id': ev['_id'],
            'status': {'$in': ['confirmed', 'completed']}
        })
        ev['rejected_count'] = mongo.db.bookings.count_documents({
            'event_id': ev['_id'],
            'status': 'rejected'
        })

    filters = {
        'status': status_filter,
        'date_from': date_from,
        'date_to': date_to,
    }
    return render_template(
        'admin/events/list.html',
        events=events,
        filters=filters,
        page=page,
        total_pages=total_pages,
    )


@events_bp.route('/create', methods=['GET', 'POST'])
@admin_required
def create_event():
    if request.method == 'POST':
        name = request.form.get('event_name', '').strip()
        description = request.form.get('description', '').strip() or request.form.get('additional_instructions', '').strip()
        event_date = request.form.get('event_date', '').strip()
        start_time = request.form.get('start_time', '').strip()
        end_time = request.form.get('end_time', '').strip()
        location = request.form.get('event_location', '').strip()
        maps_link = request.form.get('maps_link', '').strip()
        workers_required = int(request.form.get('workers_required', 1) or 1)
        salary_per_worker = float(request.form.get('salary_per_worker', 0) or 0)
        action = request.form.get('action', 'publish')

        if not name or not event_date or not location:
            flash('Event name, date, and location are required.', 'danger')
            return render_template('admin/events/create.html')

        image_path = _save_event_image(request.files.get('event_image'))
        now = datetime.utcnow()

        event_doc = {
            'event_id': _generate_event_code(),
            'name': name,
            'description': description,
            'additional_instructions': description,
            'date': event_date,
            'start_time': start_time,
            'end_time': end_time,
            'location': location,
            'maps_link': maps_link,
            'workers_required': max(1, workers_required),
            'confirmed_workers': 0,
            'salary_per_worker': max(0.0, salary_per_worker),
            'image': image_path,
            'service_type': request.form.get('service_type', 'Catering Event').strip(),
            'customer_name': request.form.get('customer_name', '').strip(),
            'status': 'published' if action == 'publish' else 'draft',
            'qr_code': None,
            'archived': False,
            'created_at': now,
            'updated_at': now,
        }

        result = mongo.db.events.insert_one(event_doc)
        event_oid = result.inserted_id

        generate_event_qr(event_oid, app_base_url=request.host_url.rstrip('/'))

        if action == 'publish':
            notified = publish_event_to_workers(event_oid)
            flash(
                f'Event "{name}" published! Visible to workers and {notified} active worker(s) notified.',
                'success',
            )
        else:
            flash(f'Event "{name}" saved as draft.', 'info')

        return redirect(url_for('events.event_detail', event_id=str(event_oid)))

    return render_template('admin/events/create.html')


@events_bp.route('/<event_id>')
@admin_required
def event_detail(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    if not event.get('qr_code'):
        generate_event_qr(event['_id'], app_base_url=request.host_url.rstrip('/'))
        event = _find_event(event['_id'])

    bookings = list(mongo.db.bookings.find({'event_id': event['_id']}).sort('updated_at', -1))
    accepted_list = []
    rejected_list = []
    withdrawn_list = []
    responded_worker_ids = set()

    for b in bookings:
        w_id = b.get('worker_id')
        if w_id:
            responded_worker_ids.add(w_id)
        worker = mongo.db.workers.find_one({'_id': w_id}) or {}
        attendance = mongo.db.attendance.find_one({
            'event_id': event['_id'],
            'worker_id': w_id,
        })
        item = {'booking': b, 'worker': worker, 'attendance': attendance}
        st = b.get('status')
        if st in ('confirmed', 'completed'):
            accepted_list.append(item)
        elif st == 'rejected':
            rejected_list.append(item)
        elif st == 'withdrawn':
            withdrawn_list.append(item)

    not_responded_workers = list(mongo.db.workers.find({
        'status': 'active',
        '_id': {'$nin': list(responded_worker_ids)},
    }).sort('full_name', 1))

    salary_records = list(mongo.db.salary.find({'event_id': event['_id']}))
    total_salary = sum(float(s.get('amount', 0)) for s in salary_records)
    paid_salary = sum(float(s.get('amount', 0)) for s in salary_records if s.get('status') == 'paid')
    remaining_vacancies = max(0, int(event.get('workers_required', 0)) - len(accepted_list))

    return render_template(
        'admin/events/detail.html',
        event=event,
        accepted_list=accepted_list,
        rejected_list=rejected_list,
        withdrawn_list=withdrawn_list,
        not_responded_workers=not_responded_workers,
        remaining_vacancies=remaining_vacancies,
        total_salary=total_salary,
        paid_salary=paid_salary,
        salary_records=salary_records,
    )


@events_bp.route('/<event_id>/edit', methods=['GET', 'POST'])
@admin_required
def edit_event(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    if request.method == 'POST':
        description = request.form.get('description', '').strip() or request.form.get('additional_instructions', '').strip()
        workers_required = max(1, int(request.form.get('workers_required', event.get('workers_required', 1)) or 1))
        confirmed_count = mongo.db.bookings.count_documents({
            'event_id': event['_id'],
            'status': {'$in': ['confirmed', 'completed']},
        })

        updates = {
            'name': request.form.get('event_name', event.get('name')).strip(),
            'description': description,
            'additional_instructions': description,
            'date': request.form.get('event_date', event.get('date')).strip(),
            'start_time': request.form.get('start_time', event.get('start_time', '')).strip(),
            'end_time': request.form.get('end_time', event.get('end_time', '')).strip(),
            'location': request.form.get('event_location', event.get('location')).strip(),
            'maps_link': request.form.get('maps_link', event.get('maps_link', '')).strip(),
            'workers_required': workers_required,
            'confirmed_workers': confirmed_count,
            'salary_per_worker': max(0.0, float(request.form.get('salary_per_worker', event.get('salary_per_worker', 0)) or 0)),
            'updated_at': datetime.utcnow(),
        }

        new_img = _save_event_image(request.files.get('event_image'))
        if new_img:
            updates['image'] = new_img

        # Auto-adjust status if capacity changed
        if event.get('status') in ('published', 'partially_filled', 'fully_booked'):
            if confirmed_count >= workers_required:
                updates['status'] = 'fully_booked'
            elif confirmed_count > 0:
                updates['status'] = 'partially_filled'
            else:
                updates['status'] = 'published'

        mongo.db.events.update_one({'_id': event['_id']}, {'$set': updates})
        updated_event = _find_event(event['_id'])

        if updated_event.get('status') in ('published', 'partially_filled', 'fully_booked', 'ongoing'):
            notify_all_active_workers(
                updated_event,
                notif_type='event_updated',
                title=f"Event Updated: {updated_event.get('name')}",
                message=(
                    f"Details for '{updated_event.get('name')}' ({updated_event.get('date')} at "
                    f"{updated_event.get('location')}) were updated by admin."
                ),
            )

        flash('Event updated successfully.', 'success')
        return redirect(url_for('events.event_detail', event_id=str(event['_id'])))

    return render_template('admin/events/edit.html', event=event)


@events_bp.route('/<event_id>/publish', methods=['POST'])
@admin_required
def publish_event(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    if event.get('status') in ('cancelled', 'completed'):
        flash('Cannot publish a cancelled or completed event.', 'warning')
        return redirect(url_for('events.event_detail', event_id=str(event['_id'])))

    notified = publish_event_to_workers(event['_id'])
    flash(f'Event published! {notified} active worker(s) notified.', 'success')
    return redirect(url_for('events.event_detail', event_id=str(event['_id'])))


@events_bp.route('/<event_id>/reopen', methods=['POST'])
@admin_required
def reopen_event(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    notified = reopen_event_vacancies(event['_id'])
    flash(f'Event vacancy reopened! Notified {notified} active worker(s).', 'success')
    return redirect(url_for('events.event_detail', event_id=str(event['_id'])))


@events_bp.route('/<event_id>/cancel', methods=['POST'])
@admin_required
def cancel_event(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    now = datetime.utcnow()
    mongo.db.events.update_one(
        {'_id': event['_id']},
        {'$set': {'status': 'cancelled', 'updated_at': now}},
    )
    mongo.db.bookings.update_many(
        {'event_id': event['_id'], 'status': {'$in': ['invited', 'confirmed']}},
        {'$set': {'status': 'cancelled', 'updated_at': now}},
    )

    notify_all_active_workers(
        event,
        notif_type='event_cancelled',
        title=f"Event Cancelled: {event.get('name')}",
        message=f"The event '{event.get('name')}' scheduled on {event.get('date')} has been cancelled by admin.",
    )

    flash('Event cancelled and workers notified.', 'info')
    return redirect(url_for('events.event_detail', event_id=str(event['_id'])))


@events_bp.route('/<event_id>/status', methods=['POST'])
@admin_required
def update_status(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    new_status = request.form.get('status', '').strip()
    allowed = {'draft', 'published', 'partially_filled', 'fully_booked', 'ongoing', 'completed'}
    if new_status not in allowed:
        flash('Invalid status value.', 'danger')
        return redirect(url_for('events.event_detail', event_id=str(event['_id'])))

    mongo.db.events.update_one(
        {'_id': event['_id']},
        {'$set': {'status': new_status, 'updated_at': datetime.utcnow()}},
    )

    if new_status == 'completed':
        absent_ids = [
            a['worker_id']
            for a in mongo.db.attendance.find({'event_id': event['_id'], 'status': 'absent'})
        ]
        mongo.db.bookings.update_many(
            {
                'event_id': event['_id'],
                'status': 'confirmed',
                'worker_id': {'$nin': absent_ids},
            },
            {'$set': {'status': 'completed', 'updated_at': datetime.utcnow()}},
        )
        records = calculate_event_salary(event['_id'])
        flash(f'Event marked completed and {len(records)} salary record(s) generated.', 'success')
    else:
        flash(f"Event status updated to {new_status.replace('_', ' ').title()}.", 'success')

    return redirect(url_for('events.event_detail', event_id=str(event['_id'])))


@events_bp.route('/<event_id>/archive', methods=['POST'])
@admin_required
def archive_event(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    mongo.db.events.update_one(
        {'_id': event['_id']},
        {'$set': {'archived': True, 'updated_at': datetime.utcnow()}},
    )
    flash('Event archived.', 'info')
    return redirect(url_for('events.list_events'))


@events_bp.route('/<event_id>/delete', methods=['POST'])
@admin_required
def delete_event(event_id):
    event = _find_event(event_id)
    if not event:
        flash('Event not found.', 'warning')
        return redirect(url_for('events.list_events'))

    mongo.db.bookings.delete_many({'event_id': event['_id']})
    mongo.db.notifications.delete_many({'event_id': event['_id']})
    mongo.db.events.delete_one({'_id': event['_id']})
    flash('Event deleted.', 'success')
    return redirect(url_for('events.list_events'))


@events_bp.route('/<event_id>/qr')
@admin_required
def generate_qr(event_id):
    event = _find_event(event_id)
    if not event:
        return jsonify({'success': False, 'message': 'Event not found'}), 404

    rel_path = generate_event_qr(event['_id'], app_base_url=request.host_url.rstrip('/'))
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': bool(rel_path), 'qr_url': url_for('static', filename=rel_path) if rel_path else None})

    flash('Event QR code regenerated.', 'success')
    return redirect(url_for('events.event_detail', event_id=str(event['_id'])))

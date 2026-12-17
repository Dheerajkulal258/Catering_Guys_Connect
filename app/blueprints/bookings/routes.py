from datetime import datetime
from bson import ObjectId
from flask import flash, redirect, render_template, request, url_for

from app.blueprints.admin.routes import admin_required
from app.blueprints.bookings import bookings_bp
from app.extensions import mongo
from app.services.notification import create_in_app_notification
from app.services.worker_selection import trigger_replacement


@bookings_bp.route('/')
@admin_required
def list_bookings():
    status_filter = request.args.get('status', '').strip()
    event_filter = request.args.get('event_id', '').strip()
    page = max(1, int(request.args.get('page', 1) or 1))
    per_page = 25

    query = {}
    if status_filter:
        query['status'] = status_filter
    if event_filter:
        try:
            query['event_id'] = ObjectId(event_filter)
        except Exception:
            pass

    total_count = mongo.db.bookings.count_documents(query)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    skip = (page - 1) * per_page

    bookings = list(mongo.db.bookings.find(query).sort('created_at', -1).skip(skip).limit(per_page))
    for b in bookings:
        b['worker'] = mongo.db.workers.find_one({'_id': b.get('worker_id')}) or {}
        b['event'] = mongo.db.events.find_one({'_id': b.get('event_id')}) or {}

    events_list = list(mongo.db.events.find({}, {'name': 1, 'date': 1}).sort('date', -1).limit(50))

    return render_template(
        'admin/bookings/list.html',
        bookings=bookings,
        events_list=events_list,
        status_filter=status_filter,
        event_filter=event_filter,
        page=page,
        total_pages=total_pages,
        total_count=total_count,
    )


@bookings_bp.route('/<booking_id>')
@admin_required
def booking_detail(booking_id):
    try:
        booking = mongo.db.bookings.find_one({'_id': ObjectId(booking_id)})
    except Exception:
        booking = None

    if not booking:
        flash('Booking not found.', 'warning')
        return redirect(url_for('bookings.list_bookings'))

    worker = mongo.db.workers.find_one({'_id': booking.get('worker_id')}) or {}
    event = mongo.db.events.find_one({'_id': booking.get('event_id')}) or {}
    attendance = mongo.db.attendance.find_one({
        'event_id': booking.get('event_id'),
        'worker_id': booking.get('worker_id'),
    })

    return render_template(
        'admin/bookings/detail.html',
        booking=booking,
        worker=worker,
        event=event,
        attendance=attendance,
    )


@bookings_bp.route('/<booking_id>/cancel', methods=['POST'])
@admin_required
def cancel_booking(booking_id):
    try:
        booking = mongo.db.bookings.find_one({'_id': ObjectId(booking_id)})
    except Exception:
        booking = None

    if not booking:
        flash('Booking not found.', 'warning')
        return redirect(url_for('bookings.list_bookings'))

    now = datetime.utcnow()
    was_confirmed = booking.get('status') == 'confirmed'

    mongo.db.bookings.update_one(
        {'_id': booking['_id']},
        {'$set': {'status': 'cancelled', 'updated_at': now}}
    )

    event = mongo.db.events.find_one({'_id': booking.get('event_id')})
    if event:
        create_in_app_notification(
            worker_id=booking['worker_id'],
            notif_type='booking_cancelled',
            title=f"Booking Cancelled: {event.get('name')}",
            message=f"Your booking for '{event.get('name')}' on {event.get('date')} was cancelled by admin.",
            event_id=event['_id']
        )

        if was_confirmed:
            confirmed_count = mongo.db.bookings.count_documents({
                'event_id': event['_id'],
                'status': 'confirmed'
            })
            req_workers = int(event.get('workers_required', 1))
            new_ev_status = 'partially_filled' if confirmed_count > 0 else 'recruiting'
            if event.get('status') not in ('completed', 'cancelled'):
                mongo.db.events.update_one(
                    {'_id': event['_id']},
                    {'$set': {
                        'confirmed_workers': confirmed_count,
                        'status': new_ev_status if confirmed_count < req_workers else 'fully_booked',
                        'updated_at': now,
                    }}
                )
            trigger_replacement(event['_id'])

    flash('Booking cancelled and replacement worker notified if applicable.', 'info')
    return redirect(request.referrer or url_for('bookings.list_bookings'))

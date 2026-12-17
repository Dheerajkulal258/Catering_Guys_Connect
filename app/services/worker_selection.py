"""
Simple Event Broadcast & Atomic Worker Booking Service for Catering Guys Connect.

Supports the Zomato-style self-selection workflow:
1. Admin publishes an event -> visible to all active workers + in-app notification sent.
2. Any active worker can Accept or Reject an open event (one response per event).
3. Acceptance uses MongoDB atomic conditional updates (`find_one_and_update`) so
   two workers can never take the final slot simultaneously.
4. Once `confirmed_workers == workers_required`, status becomes `fully_booked`
   and the admin is notified.
5. Existing `select_workers_for_event` / `handle_booking_response` / `trigger_replacement`
   functions remain intact for backward compatibility.
"""
from datetime import datetime
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.extensions import mongo, socketio
from app.services.notification import (
    create_admin_notification,
    create_in_app_notification,
    notify_all_active_workers,
    notify_event_full,
    send_whatsapp_notification,
)


def _to_oid(value):
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(value)
    except Exception:
        return value


def _times_overlap(start1, end1, start2, end2):
    if not start1 or not end1 or not start2 or not end2:
        return True
    return start1 < end2 and start2 < end1


def _has_overlapping_booking(worker_id, target_event):
    target_date = target_event.get('date')
    if not target_date:
        return False

    confirmed = list(mongo.db.bookings.find({
        'worker_id': worker_id,
        'status': 'confirmed',
        'event_id': {'$ne': target_event['_id']},
    }))
    for b in confirmed:
        other = mongo.db.events.find_one({'_id': b['event_id']})
        if not other or other.get('status') in ('cancelled', 'completed'):
            continue
        if str(other.get('date', '')) == str(target_date):
            if _times_overlap(
                target_event.get('start_time', ''),
                target_event.get('end_time', ''),
                other.get('start_time', ''),
                other.get('end_time', ''),
            ):
                return True
    return False


# ---------------------------------------------------------------------------
# Simple Broadcast & Self-Selection Workflow (Zomato-style)
# ---------------------------------------------------------------------------

def publish_event_to_workers(event_id):
    """
    Publish an event so it appears on the Worker Dashboard and notifies all active workers.
    """
    event_oid = _to_oid(event_id)
    event = mongo.db.events.find_one({'_id': event_oid})
    if not event or event.get('status') in ('cancelled', 'completed'):
        return 0

    confirmed_count = mongo.db.bookings.count_documents({
        'event_id': event['_id'],
        'status': {'$in': ['confirmed', 'completed']},
    })
    req_workers = int(event.get('workers_required', 1))
    if confirmed_count >= req_workers:
        new_status = 'fully_booked'
    elif confirmed_count > 0:
        new_status = 'partially_filled'
    else:
        new_status = 'published'

    now = datetime.utcnow()
    mongo.db.events.update_one(
        {'_id': event['_id']},
        {'$set': {'status': new_status, 'confirmed_workers': confirmed_count, 'updated_at': now}},
    )

    sent_count = notify_all_active_workers(event, notif_type='new_event')
    socketio.emit('event_updated', {'event_id': str(event['_id']), 'status': new_status})
    return sent_count


def accept_event_for_worker(event_id, worker_id):
    """
    Atomically accept an open catering event for a worker.
    Prevents duplicate acceptance/response and prevents exceeding `workers_required`.
    """
    event_oid = _to_oid(event_id)
    worker_oid = _to_oid(worker_id)

    worker = mongo.db.workers.find_one({'_id': worker_oid})
    if not worker or worker.get('status') != 'active':
        return False, 'Your worker account is not active.'

    event = mongo.db.events.find_one({'_id': event_oid})
    if not event:
        return False, 'Event not found.'

    if event.get('status') in ('draft', 'cancelled', 'completed'):
        return False, 'This event is not open for bookings.'

    if event.get('status') == 'fully_booked':
        return False, 'This event is already Fully Booked.'

    existing = mongo.db.bookings.find_one({'event_id': event['_id'], 'worker_id': worker['_id']})
    if existing and existing.get('status') in ('confirmed', 'completed'):
        return False, 'You have already accepted this event.'
    if existing and existing.get('status') == 'rejected':
        return False, 'You already rejected this event.'
    if existing and existing.get('status') == 'withdrawn':
        return False, 'You previously withdrew from this event.'

    if _has_overlapping_booking(worker['_id'], event):
        return False, 'You already have an overlapping confirmed event at this date and time.'

    now = datetime.utcnow()

    # Ensure confirmed_workers counter exists before atomic $lt check
    actual_confirmed = mongo.db.bookings.count_documents({
        'event_id': event['_id'],
        'status': {'$in': ['confirmed', 'completed']},
    })
    mongo.db.events.update_one(
        {'_id': event['_id'], 'confirmed_workers': {'$exists': False}},
        {'$set': {'confirmed_workers': actual_confirmed}},
    )

    # Atomic conditional slot reservation: succeeds ONLY if confirmed_workers < workers_required
    updated_event = mongo.db.events.find_one_and_update(
        {
            '_id': event['_id'],
            'status': {'$in': ['published', 'recruiting', 'partially_filled']},
            '$expr': {'$lt': ['$confirmed_workers', '$workers_required']},
        },
        {
            '$inc': {'confirmed_workers': 1},
            '$set': {'updated_at': now},
        },
        return_document=True,
    )

    if not updated_event:
        return False, 'Sorry, this event is already Fully Booked.'

    # Save or update single booking document per (event_id, worker_id)
    try:
        if existing:
            mongo.db.bookings.update_one(
                {'_id': existing['_id']},
                {'$set': {
                    'status': 'confirmed',
                    'confirmed_at': now,
                    'updated_at': now,
                }},
            )
        else:
            mongo.db.bookings.insert_one({
                'event_id': event['_id'],
                'worker_id': worker['_id'],
                'status': 'confirmed',
                'wave': 1,
                'invited_at': now,
                'confirmed_at': now,
                'rejected_at': None,
                'withdrawn_at': None,
                'created_at': now,
                'updated_at': now,
            })
    except DuplicateKeyError:
        # Roll back atomic counter if a concurrent duplicate insert occurred
        mongo.db.events.update_one({'_id': event['_id']}, {'$inc': {'confirmed_workers': -1}})
        return False, 'You have already responded to this event.'

    new_confirmed = int(updated_event.get('confirmed_workers', actual_confirmed + 1))
    req_workers = int(updated_event.get('workers_required', 1))
    new_status = 'fully_booked' if new_confirmed >= req_workers else 'partially_filled'

    mongo.db.events.update_one(
        {'_id': event['_id']},
        {'$set': {'status': new_status, 'updated_at': now}},
    )

    # Notifications: Worker confirmation + Admin update (+ Admin full alert if complete)
    create_in_app_notification(
        worker_id=worker['_id'],
        notif_type='booking_confirmed',
        title=f"Event Accepted: {event.get('name')}",
        message=(
            f"You are confirmed for '{event.get('name')}' on {event.get('date')} "
            f"at {event.get('location')}. Payment: ₹{event.get('salary_per_worker', 0)}."
        ),
        event_id=event['_id'],
    )

    create_admin_notification(
        notif_type='worker_accepted',
        title=f"Worker Accepted: {event.get('name')}",
        message=f"{worker.get('full_name')} accepted '{event.get('name')}' ({new_confirmed}/{req_workers}).",
        event_id=event['_id'],
        worker_id=worker['_id'],
    )

    if new_confirmed >= req_workers:
        create_admin_notification(
            notif_type='event_full',
            title=f"Event Fully Booked ({new_confirmed}/{req_workers})",
            message=f"All {req_workers} required workers are now confirmed for '{event.get('name')}'.",
            event_id=event['_id'],
        )
        mongo.db.bookings.update_many(
            {'event_id': event['_id'], 'status': 'invited'},
            {'$set': {'status': 'closed', 'updated_at': now}},
        )

    socketio.emit('booking_updated', {
        'event_id': str(event['_id']),
        'confirmed_workers': new_confirmed,
        'workers_required': req_workers,
        'status': new_status,
    })
    return True, f"Accepted '{event.get('name')}'! You are confirmed ({new_confirmed}/{req_workers})."


def reject_event_for_worker(event_id, worker_id, reason=''):
    """Record a worker's rejection for an event without counting toward accepted workers."""
    event_oid = _to_oid(event_id)
    worker_oid = _to_oid(worker_id)

    worker = mongo.db.workers.find_one({'_id': worker_oid})
    if not worker or worker.get('status') != 'active':
        return False, 'Your worker account is not active.'

    event = mongo.db.events.find_one({'_id': event_oid})
    if not event:
        return False, 'Event not found.'

    existing = mongo.db.bookings.find_one({'event_id': event['_id'], 'worker_id': worker['_id']})
    if existing and existing.get('status') in ('confirmed', 'completed'):
        return False, 'You already accepted this event. Use Withdraw if you need to cancel.'
    if existing and existing.get('status') == 'rejected':
        return True, 'You have already rejected this event.'

    now = datetime.utcnow()
    if existing:
        mongo.db.bookings.update_one(
            {'_id': existing['_id']},
            {'$set': {
                'status': 'rejected',
                'rejection_reason': reason,
                'rejected_at': now,
                'updated_at': now,
            }},
        )
    else:
        mongo.db.bookings.insert_one({
            'event_id': event['_id'],
            'worker_id': worker['_id'],
            'status': 'rejected',
            'wave': 1,
            'rejection_reason': reason,
            'invited_at': now,
            'confirmed_at': None,
            'rejected_at': now,
            'withdrawn_at': None,
            'created_at': now,
            'updated_at': now,
        })

    create_admin_notification(
        notif_type='worker_rejected',
        title=f"Worker Rejected: {event.get('name')}",
        message=f"{worker.get('full_name')} rejected '{event.get('name')}'.",
        event_id=event['_id'],
        worker_id=worker['_id'],
    )
    return True, f"Rejected '{event.get('name')}'. It has been moved to your Rejected Events."


def withdraw_event_for_worker(event_id, worker_id, reason=''):
    """Withdraw a confirmed worker from an event, release the slot, and notify admin."""
    event_oid = _to_oid(event_id)
    worker_oid = _to_oid(worker_id)

    worker = mongo.db.workers.find_one({'_id': worker_oid}) or {}
    event = mongo.db.events.find_one({'_id': event_oid})
    if not event:
        return False, 'Event not found.'

    booking = mongo.db.bookings.find_one({
        'event_id': event['_id'],
        'worker_id': worker_oid,
        'status': 'confirmed',
    })
    if not booking:
        return False, 'You can only withdraw from accepted events.'

    now = datetime.utcnow()
    mongo.db.bookings.update_one(
        {'_id': booking['_id']},
        {'$set': {
            'status': 'withdrawn',
            'withdrawal_reason': reason,
            'withdrawn_at': now,
            'updated_at': now,
        }},
    )

    confirmed_count = mongo.db.bookings.count_documents({
        'event_id': event['_id'],
        'status': {'$in': ['confirmed', 'completed']},
    })
    req_workers = int(event.get('workers_required', 1))
    if event.get('status') not in ('cancelled', 'completed'):
        new_status = 'partially_filled' if confirmed_count > 0 else 'published'
        mongo.db.events.update_one(
            {'_id': event['_id']},
            {'$set': {
                'confirmed_workers': confirmed_count,
                'status': new_status,
                'updated_at': now,
            }},
        )

    create_admin_notification(
        notif_type='worker_withdrew',
        title=f"Worker Withdrew: {event.get('name')}",
        message=(
            f"{worker.get('full_name', 'A worker')} withdrew from '{event.get('name')}' "
            f"({confirmed_count}/{req_workers}). Reason: {reason or 'Not specified'}."
        ),
        event_id=event['_id'],
        worker_id=worker_oid,
    )

    socketio.emit('booking_updated', {
        'event_id': str(event['_id']),
        'confirmed_workers': confirmed_count,
        'workers_required': req_workers,
    })
    return True, 'You have withdrawn from this event. Admin has been notified.'


def reopen_event_vacancies(event_id):
    """
    Allow admin to reopen open slots on an event (e.g. after withdrawal) and
    notify active workers who have not yet accepted/rejected/withdrawn.
    """
    event_oid = _to_oid(event_id)
    event = mongo.db.events.find_one({'_id': event_oid})
    if not event or event.get('status') in ('cancelled', 'completed'):
        return 0

    confirmed_count = mongo.db.bookings.count_documents({
        'event_id': event['_id'],
        'status': {'$in': ['confirmed', 'completed']},
    })
    req_workers = int(event.get('workers_required', 1))
    if confirmed_count >= req_workers:
        return 0

    new_status = 'partially_filled' if confirmed_count > 0 else 'published'
    mongo.db.events.update_one(
        {'_id': event['_id']},
        {'$set': {'status': new_status, 'confirmed_workers': confirmed_count, 'updated_at': datetime.utcnow()}},
    )

    responded_ids = [
        b['worker_id']
        for b in mongo.db.bookings.find({'event_id': event['_id'], 'status': {'$in': ['confirmed', 'rejected', 'withdrawn', 'completed']}})
    ]
    remaining = req_workers - confirmed_count
    return notify_all_active_workers(
        event,
        notif_type='vacancy_reopened',
        title=f"Vacancy Reopened: {event.get('name')}",
        message=(
            f"{remaining} spot(s) are open for '{event.get('name')}' on {event.get('date')} "
            f"at {event.get('location')} (Pay: ₹{event.get('salary_per_worker', 0)})."
        ),
        exclude_worker_ids=responded_ids,
    )


# ---------------------------------------------------------------------------
# Backward-Compatible Wrappers
# ---------------------------------------------------------------------------

def select_workers_for_event(event_id, wave=1):
    """Broadcast published event to workers (replaces multi-wave AI selection in core flow)."""
    publish_event_to_workers(event_id)
    return []


def invite_selected_workers(event_id, worker_ids):
    """Optional compatibility helper if admin invites specific workers directly."""
    return []


def handle_booking_response(booking_id, response_status, reason=''):
    """Compatibility wrapper forwarding booking accept/reject to atomic event handlers."""
    b_obj_id = _to_oid(booking_id)
    booking = mongo.db.bookings.find_one({'_id': b_obj_id})
    if not booking:
        return False, 'Booking not found.'
    if response_status == 'confirmed':
        return accept_event_for_worker(booking['event_id'], booking['worker_id'])
    if response_status == 'rejected':
        return reject_event_for_worker(booking['event_id'], booking['worker_id'], reason=reason)
    return False, 'Invalid response status.'


def trigger_replacement(event_id):
    """Reopen event vacancy and notify remaining active workers."""
    return reopen_event_vacancies(event_id)

"""
Notification service for Catering Guys Connect.
Handles in-app notifications (MongoDB + SocketIO) and WhatsApp Business API.
"""
import os
import logging
import requests
from datetime import datetime
from bson import ObjectId
from app.extensions import mongo, socketio

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# In-app notifications
# ---------------------------------------------------------------------------

def create_in_app_notification(worker_id, notif_type, title, message, event_id=None):
    """
    Insert a notification document into mongo.db.notifications and emit a
    real-time SocketIO event to the worker's personal room.

    :param worker_id: str or ObjectId – the recipient worker
    :param notif_type: str – e.g. 'invitation', 'event_full', 'salary_paid'
    :param title: str – short notification title
    :param message: str – full notification body
    :param event_id: str or ObjectId or None – related event (optional)
    :returns: inserted ObjectId, or None on error
    """
    try:
        worker_oid = ObjectId(worker_id) if not isinstance(worker_id, ObjectId) else worker_id
        event_oid = None
        if event_id:
            event_oid = ObjectId(event_id) if not isinstance(event_id, ObjectId) else event_id

        notification = {
            'target_role': 'worker',
            'worker_id': worker_oid,
            'type': notif_type,
            'title': title,
            'message': message,
            'event_id': event_oid,
            'read': False,
            'status': 'unread',
            'created_at': datetime.utcnow(),
            'read_at': None,
        }
        result = mongo.db.notifications.insert_one(notification)
        inserted_id = result.inserted_id

        # Push real-time event to the worker's SocketIO room
        try:
            payload = {
                'id': str(inserted_id),
                'type': notif_type,
                'title': title,
                'message': message,
                'event_id': str(event_oid) if event_oid else None,
                'created_at': datetime.utcnow().isoformat(),
            }
            socketio.emit('new_notification', payload, room=f'worker_{str(worker_oid)}')
        except Exception as sock_err:
            logger.warning('SocketIO emit failed for notification %s: %s', inserted_id, sock_err)

        return inserted_id

    except Exception as exc:
        logger.error('create_in_app_notification error: %s', exc)
        return None


def get_worker_notifications(worker_id, limit=20, unread_only=False):
    """
    Return a list of notification dicts for the given worker, newest first.

    :param worker_id: str or ObjectId
    :param limit: int – max number to return
    :param unread_only: bool – if True, only return unread notifications
    :returns: list of dicts
    """
    try:
        worker_oid = ObjectId(worker_id) if not isinstance(worker_id, ObjectId) else worker_id
        query = {'worker_id': worker_oid, 'target_role': {'$ne': 'admin'}}
        if unread_only:
            query['read'] = False

        notifications = list(
            mongo.db.notifications
            .find(query)
            .sort('created_at', -1)
            .limit(limit)
        )
        # Convert ObjectIds to strings for JSON serialisation
        for n in notifications:
            n['_id'] = str(n['_id'])
            n['worker_id'] = str(n['worker_id'])
            if n.get('event_id'):
                n['event_id'] = str(n['event_id'])
        return notifications

    except Exception as exc:
        logger.error('get_worker_notifications error: %s', exc)
        return []


def mark_notifications_read(worker_id):
    """
    Mark all unread notifications for a worker as read.

    :param worker_id: str or ObjectId
    :returns: number of documents modified
    """
    try:
        worker_oid = ObjectId(worker_id) if not isinstance(worker_id, ObjectId) else worker_id
        result = mongo.db.notifications.update_many(
            {'worker_id': worker_oid, 'read': False},
            {'$set': {'read': True, 'status': 'read', 'read_at': datetime.utcnow()}}
        )
        return result.modified_count
    except Exception as exc:
        logger.error('mark_notifications_read error: %s', exc)
        return 0


def notify_event_full(event_id):
    """
    Notify all workers with status='invited' for the given event that the
    event is now full (they were not selected).

    :param event_id: str or ObjectId
    """
    try:
        event_oid = ObjectId(event_id) if not isinstance(event_id, ObjectId) else event_id
        event = mongo.db.events.find_one({'_id': event_oid})
        event_name = event.get('name', 'an event') if event else 'an event'

        invited_bookings = list(mongo.db.bookings.find(
            {'event_id': event_oid, 'status': 'invited'}
        ))

        for booking in invited_bookings:
            w_id = booking.get('worker_id')
            if not w_id:
                continue
            create_in_app_notification(
                worker_id=w_id,
                notif_type='event_full',
                title='Event Now Full',
                message=(
                    f'Unfortunately, "{event_name}" has reached its required '
                    f'number of workers. Your invitation has been cancelled.'
                ),
                event_id=event_oid,
            )
    except Exception as exc:
        logger.error('notify_event_full error: %s', exc)


# ---------------------------------------------------------------------------
# Admin & Broadcast Notifications
# ---------------------------------------------------------------------------

def create_admin_notification(notif_type, title, message, event_id=None, worker_id=None):
    """Insert an in-app notification for admins (target_role='admin') and emit SocketIO event."""
    try:
        event_oid = None
        if event_id:
            event_oid = ObjectId(event_id) if not isinstance(event_id, ObjectId) else event_id
        worker_oid = None
        if worker_id:
            worker_oid = ObjectId(worker_id) if not isinstance(worker_id, ObjectId) else worker_id

        doc = {
            'target_role': 'admin',
            'worker_id': worker_oid,
            'type': notif_type,
            'title': title,
            'message': message,
            'event_id': event_oid,
            'read': False,
            'status': 'unread',
            'created_at': datetime.utcnow(),
            'read_at': None,
        }
        res = mongo.db.notifications.insert_one(doc)
        try:
            socketio.emit('admin_notification', {
                'id': str(res.inserted_id),
                'type': notif_type,
                'title': title,
                'message': message,
                'event_id': str(event_oid) if event_oid else None,
            })
        except Exception:
            pass
        return res.inserted_id
    except Exception as exc:
        logger.error('create_admin_notification error: %s', exc)
        return None


def get_admin_notifications(limit=15, unread_only=False):
    """Return latest notifications directed to admins."""
    try:
        query = {'target_role': 'admin'}
        if unread_only:
            query['read'] = False
        return list(mongo.db.notifications.find(query).sort('created_at', -1).limit(limit))
    except Exception as exc:
        logger.error('get_admin_notifications error: %s', exc)
        return []


def mark_admin_notifications_read():
    """Mark all unread admin notifications as read."""
    try:
        res = mongo.db.notifications.update_many(
            {'target_role': 'admin', 'read': False},
            {'$set': {'read': True, 'status': 'read', 'read_at': datetime.utcnow()}},
        )
        return res.modified_count
    except Exception as exc:
        logger.error('mark_admin_notifications_read error: %s', exc)
        return 0


def notify_all_active_workers(event, notif_type='new_event', title=None, message=None,
                              exclude_worker_ids=None):
    """
    Send an in-app notification to all active workers (for published, updated,
    cancelled, or reopened catering events).
    """
    try:
        excluded = set(exclude_worker_ids or [])
        query = {'status': 'active'}
        if excluded:
            query['_id'] = {'$nin': list(excluded)}

        workers = list(mongo.db.workers.find(query, {'_id': 1}))
        ev_name = event.get('name', 'Catering Event')
        ev_date = event.get('date', '')
        ev_loc = event.get('location', '')
        pay = event.get('salary_per_worker', 0)

        final_title = title or f"New Catering Event: {ev_name}"
        final_msg = message or (
            f"{ev_name} on {ev_date} at {ev_loc} — Pay: ₹{pay}. "
            f"Open your dashboard to Accept or Reject."
        )

        sent = 0
        for w in workers:
            if create_in_app_notification(
                worker_id=w['_id'],
                notif_type=notif_type,
                title=final_title,
                message=final_msg,
                event_id=event['_id'],
            ):
                sent += 1
        return sent
    except Exception as exc:
        logger.error('notify_all_active_workers error: %s', exc)
        return 0


# ---------------------------------------------------------------------------
# WhatsApp Business Cloud API
# ---------------------------------------------------------------------------

def normalize_whatsapp_phone(phone, default_country_code=None):
    """
    Normalize a phone number to international digits (without '+') for Meta WhatsApp API.
    If a 10-digit local number (or 0-prefixed 11-digit) is passed, prepends default_country_code (91).
    """
    if not phone:
        return ''
    digits = ''.join(ch for ch in str(phone) if ch.isdigit())
    if not digits:
        return ''
    cc = (default_country_code or os.environ.get('WHATSAPP_DEFAULT_COUNTRY_CODE', '91')).strip().lstrip('+')
    if len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) == 10 and cc:
        digits = f'{cc}{digits}'
    return digits


def get_whatsapp_config():
    """Load WhatsApp Cloud API config from environment variables, falling back to MongoDB settings."""
    api_token = os.environ.get('WHATSAPP_API_TOKEN', '').strip()
    phone_number_id = os.environ.get('WHATSAPP_PHONE_NUMBER_ID', '').strip()
    api_version = os.environ.get('WHATSAPP_API_VERSION', 'v19.0').strip() or 'v19.0'
    country_code = os.environ.get('WHATSAPP_DEFAULT_COUNTRY_CODE', '91').strip() or '91'
    template_name = os.environ.get('WHATSAPP_TEMPLATE_NAME', 'hello_world').strip() or 'hello_world'
    source = 'env' if (api_token and phone_number_id) else 'none'

    try:
        settings_doc = mongo.db.settings.find_one({'key': 'system'}) or {}
        if not api_token:
            api_token = (settings_doc.get('whatsapp_api_token') or '').strip()
        if not phone_number_id:
            phone_number_id = (settings_doc.get('whatsapp_phone_number_id') or '').strip()
        if settings_doc.get('whatsapp_default_country_code'):
            country_code = str(settings_doc.get('whatsapp_default_country_code')).strip()
        if settings_doc.get('whatsapp_template_name'):
            template_name = str(settings_doc.get('whatsapp_template_name')).strip()
        if source == 'none' and api_token and phone_number_id:
            source = 'settings'
    except Exception:
        pass

    return {
        'api_token': api_token,
        'phone_number_id': phone_number_id,
        'api_version': api_version,
        'country_code': country_code,
        'template_name': template_name,
        'configured': bool(api_token and phone_number_id),
        'source': source,
    }


def _log_whatsapp_attempt(phone, message, ok, detail):
    try:
        mongo.db.whatsapp_logs.insert_one({
            'phone': phone,
            'message': message[:300],
            'success': ok,
            'detail': detail,
            'created_at': datetime.utcnow(),
        })
    except Exception:
        pass


def send_whatsapp_detailed(phone, message):
    """
    Send a WhatsApp message via Meta Business Cloud API and return (success, detail_message).
    Normalizes 10-digit numbers with default country code and falls back to an approved
    template message if Meta blocks free-form text outside the 24-hour window.
    """
    cfg = get_whatsapp_config()
    if not cfg['configured']:
        detail = 'WhatsApp API credentials not configured (set WHATSAPP_API_TOKEN & WHATSAPP_PHONE_NUMBER_ID in .env or Admin Settings).'
        logger.info('%s Skipping message to %s', detail, phone)
        _log_whatsapp_attempt(phone, message, False, detail)
        return False, detail

    clean_phone = normalize_whatsapp_phone(phone, cfg['country_code'])
    if not clean_phone:
        detail = 'Invalid or empty recipient phone number.'
        _log_whatsapp_attempt(str(phone), message, False, detail)
        return False, detail

    url = f"https://graph.facebook.com/{cfg['api_version']}/{cfg['phone_number_id']}/messages"
    headers = {
        'Authorization': f"Bearer {cfg['api_token']}",
        'Content-Type': 'application/json',
    }
    text_payload = {
        'messaging_product': 'whatsapp',
        'to': clean_phone,
        'type': 'text',
        'text': {'body': message},
    }

    try:
        response = requests.post(url, json=text_payload, headers=headers, timeout=10)
        if response.status_code == 200:
            detail = f'WhatsApp text message delivered to +{clean_phone}.'
            logger.info(detail)
            _log_whatsapp_attempt(clean_phone, message, True, detail)
            return True, detail

        err_text = response.text
        # If outside 24-hour customer service window (131047) or uninitiated chat, try template fallback
        if cfg['template_name'] and ('131047' in err_text or 'Re-engagement' in err_text):
            tpl_payload = {
                'messaging_product': 'whatsapp',
                'to': clean_phone,
                'type': 'template',
                'template': {
                    'name': cfg['template_name'],
                    'language': {'code': 'en_US'},
                },
            }
            tpl_resp = requests.post(url, json=tpl_payload, headers=headers, timeout=10)
            if tpl_resp.status_code == 200:
                detail = f"Sent fallback template '{cfg['template_name']}' to +{clean_phone} (24h text window was closed)."
                logger.info(detail)
                _log_whatsapp_attempt(clean_phone, message, True, detail)
                return True, detail
            err_text = f"Text failed ({err_text}); Template '{cfg['template_name']}' failed ({tpl_resp.text})"

        detail = f'Meta API returned {response.status_code}: {err_text}'
        logger.warning('WhatsApp failed for %s: %s', clean_phone, detail)
        _log_whatsapp_attempt(clean_phone, message, False, detail)
        return False, detail

    except requests.RequestException as exc:
        detail = f'Network error contacting Meta WhatsApp API: {exc}'
        logger.error(detail)
        _log_whatsapp_attempt(clean_phone, message, False, detail)
        return False, detail


def send_whatsapp_notification(phone, message):
    """Boolean wrapper around send_whatsapp_detailed()."""
    ok, _ = send_whatsapp_detailed(phone, message)
    return ok


# ---------------------------------------------------------------------------
# Convenience: job invitation notification
# ---------------------------------------------------------------------------

def send_job_invitation(worker_id, event_id):
    """
    Send both an in-app and a WhatsApp notification to a worker inviting them
    to confirm a booking for the given event.

    :param worker_id: str or ObjectId
    :param event_id: str or ObjectId
    """
    try:
        worker_oid = ObjectId(worker_id) if not isinstance(worker_id, ObjectId) else worker_id
        event_oid = ObjectId(event_id) if not isinstance(event_id, ObjectId) else event_id

        worker = mongo.db.workers.find_one({'_id': worker_oid})
        event = mongo.db.events.find_one({'_id': event_oid})

        if not worker or not event:
            logger.warning('send_job_invitation: worker or event not found')
            return

        event_name = event.get('name', 'an event')
        event_date = event.get('date', 'TBD')
        worker_name = worker.get('full_name', 'Worker')

        # In-app notification
        create_in_app_notification(
            worker_id=worker_oid,
            notif_type='invitation',
            title='New Job Invitation',
            message=(
                f'Hi {worker_name}, you have been invited to work at '
                f'"{event_name}" on {event_date}. Please log in to confirm or decline.'
            ),
            event_id=event_oid,
        )

        # WhatsApp notification
        phone = worker.get('whatsapp') or worker.get('phone', '')
        if phone:
            wa_message = (
                f'🎉 Hi {worker_name}!\n\n'
                f'You have a new job invitation for *{event_name}* on {event_date}.\n'
                f'Please log in to Catering Guys Connect to confirm or decline.'
            )
            send_whatsapp_notification(phone, wa_message)

    except Exception as exc:
        logger.error('send_job_invitation error: %s', exc)

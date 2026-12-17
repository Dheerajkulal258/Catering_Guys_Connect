"""
QR Code service for Catering Guys Connect.
Generates event check-in/check-out QR codes and verifies scanned payloads.
"""
import os
import json
import logging
import qrcode
from datetime import datetime
from bson import ObjectId
from flask import current_app, url_for
from app.extensions import mongo

logger = logging.getLogger(__name__)

QR_SUBDIR = os.path.join('app', 'static', 'uploads', 'qr')


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_event_id(event_id):
    """Return (ObjectId, str) tuple for the given event_id input."""
    if isinstance(event_id, ObjectId):
        return event_id, str(event_id)
    try:
        oid = ObjectId(event_id)
        return oid, str(oid)
    except Exception:
        return event_id, str(event_id)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_event_qr(event_id, app_base_url=None):
    """
    Generate a QR code PNG for an event's attendance scan URL.

    The QR encodes: <base_url>/attendance/scan/<event_id>

    The file is saved to app/static/uploads/qr/<event_id>.png and the
    relative static path ('uploads/qr/<event_id>.png') is returned.

    :param event_id: str or ObjectId
    :param app_base_url: str or None – override base URL (e.g. from config)
    :returns: str relative static path, or None on error
    """
    try:
        oid, eid_str = _resolve_event_id(event_id)

        event = mongo.db.events.find_one({'_id': oid})
        if not event:
            logger.warning('generate_event_qr: event %s not found', eid_str)
            return None

        # Determine base URL
        if not app_base_url:
            try:
                app_base_url = current_app.config.get('APP_BASE_URL', '').rstrip('/')
            except RuntimeError:
                app_base_url = ''

        scan_url = f'{app_base_url}/attendance/scan/{eid_str}'

        # Ensure output directory exists
        os.makedirs(QR_SUBDIR, exist_ok=True)

        filename = f'{eid_str}.png'
        filepath = os.path.join(QR_SUBDIR, filename)

        # Generate QR code
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=4,
        )
        qr.add_data(scan_url)
        qr.make(fit=True)

        img = qr.make_image(fill_color='#1a1a2e', back_color='white')
        img.save(filepath)

        rel_path = f'uploads/qr/{filename}'

        # Store path in event document
        mongo.db.events.update_one(
            {'_id': oid},
            {'$set': {'qr_code': rel_path, 'updated_at': datetime.utcnow()}}
        )

        logger.info('QR code generated for event %s → %s', eid_str, filepath)
        return rel_path

    except Exception as exc:
        logger.error('generate_event_qr error for %s: %s', event_id, exc)
        return None


def generate_event_qr_typed(event_id, qr_type='checkin'):
    """
    Generate a QR code for checkin or checkout, encoding a JSON payload.

    Saves to app/static/uploads/qr/event_<id>_<type>.png and updates the
    corresponding event field (qr_checkin / qr_checkout).

    :param event_id: str or ObjectId
    :param qr_type: 'checkin' or 'checkout'
    :returns: relative static path string, or None
    """
    try:
        oid, eid_str = _resolve_event_id(event_id)

        event = mongo.db.events.find_one({'_id': oid})
        if not event:
            return None

        os.makedirs(QR_SUBDIR, exist_ok=True)

        filename = f'event_{eid_str}_{qr_type}.png'
        filepath = os.path.join(QR_SUBDIR, filename)

        payload = {
            'event_id': eid_str,
            'event_code': event.get('event_id', ''),
            'event_name': event.get('name', ''),
            'type': qr_type,
            'date': str(event.get('date', '')),
            'created_at': datetime.utcnow().isoformat(),
        }
        qr_text = json.dumps(payload)

        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=4,
        )
        qr.add_data(qr_text)
        qr.make(fit=True)

        img = qr.make_image(fill_color='#1a1a2e', back_color='white')
        img.save(filepath)

        rel_path = f'uploads/qr/{filename}'
        field_name = 'qr_checkin' if qr_type == 'checkin' else 'qr_checkout'
        mongo.db.events.update_one(
            {'_id': oid},
            {'$set': {field_name: rel_path, 'updated_at': datetime.utcnow()}}
        )
        return rel_path

    except Exception as exc:
        logger.error('generate_event_qr_typed error: %s', exc)
        return None


def get_qr_url(event_id):
    """
    Return the static URL path for the event's QR code PNG.

    If the PNG does not yet exist on disk, generate it first.

    :param event_id: str or ObjectId
    :returns: str like 'uploads/qr/<event_id>.png', or None
    """
    try:
        oid, eid_str = _resolve_event_id(event_id)

        filename = f'{eid_str}.png'
        filepath = os.path.join(QR_SUBDIR, filename)

        if not os.path.exists(filepath):
            return generate_event_qr(event_id)

        return f'uploads/qr/{filename}'

    except Exception as exc:
        logger.error('get_qr_url error: %s', exc)
        return None


def verify_qr_code(qr_data):
    """
    Verify a scanned QR code and return the decoded payload dict.

    Accepts:
    - JSON string (typed QR payload)
    - Plain event_id string
    - Dict (already decoded)

    :param qr_data: str or dict
    :returns: dict with 'event_id', 'type', 'event' keys, or None
    """
    if not qr_data:
        return None

    try:
        if isinstance(qr_data, dict):
            payload = qr_data
        elif isinstance(qr_data, str) and qr_data.strip().startswith('{'):
            payload = json.loads(qr_data)
        else:
            payload = {'event_id': str(qr_data).strip(), 'type': 'checkin'}

        event_id = payload.get('event_id')
        if not event_id:
            return None

        try:
            event = mongo.db.events.find_one({'_id': ObjectId(event_id)})
        except Exception:
            event = mongo.db.events.find_one({'event_id': event_id})

        if not event:
            return None

        payload['event'] = event
        return payload

    except Exception as exc:
        logger.error('verify_qr_code error: %s', exc)
        return None

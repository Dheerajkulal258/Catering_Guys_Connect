def send_whatsapp_notification(phone, message):
    """Send WhatsApp notification via Business API."""
    pass


def send_job_invitation(worker_id, event_id):
    """Send job invitation notification to a worker."""
    pass


def create_in_app_notification(worker_id, notif_type, title, message, event_id=None):
    """Create an in-app notification record for a worker."""
    from app.extensions import mongo
    from datetime import datetime
    from bson import ObjectId

    notification = {
        'worker_id': ObjectId(worker_id),
        'type': notif_type,
        'title': title,
        'message': message,
        'event_id': ObjectId(event_id) if event_id else None,
        'status': 'unread',
        'created_at': datetime.utcnow(),
        'read_at': None,
    }
    mongo.db.notifications.insert_one(notification)

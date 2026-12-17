"""
APScheduler background jobs for Catering Guys Connect.
Registered via register_jobs(scheduler) called from app/__init__.py.
"""
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Job implementations
# ---------------------------------------------------------------------------

def check_expired_invitations(app):
    """
    Mark booking invitations as 'expired' when the event's
    confirmation_deadline has passed. Then attempt to find replacement workers.
    """
    with app.app_context():
        try:
            from app.extensions import mongo
            from app.services.worker_selection import trigger_replacement

            now = datetime.utcnow()
            now_iso = now.strftime('%Y-%m-%dT%H:%M')

            # Find events whose deadline has passed (supports datetime or ISO string)
            candidates = list(mongo.db.events.find({
                'status': {'$in': ['recruiting', 'partially_filled']},
                'confirmation_deadline': {'$nin': [None, '']},
            }))
            past_deadline_events = []
            for ev in candidates:
                dl = ev.get('confirmation_deadline')
                if isinstance(dl, datetime) and dl < now:
                    past_deadline_events.append(ev)
                elif isinstance(dl, str) and dl < now_iso:
                    past_deadline_events.append(ev)

            expired_count = 0
            for event in past_deadline_events:
                result = mongo.db.bookings.update_many(
                    {'event_id': event['_id'], 'status': 'invited'},
                    {
                        '$set': {
                            'status': 'expired',
                            'updated_at': now,
                        }
                    }
                )
                expired_count += result.modified_count

                # Attempt replacement (best-effort — module may not exist yet)
                try:
                    trigger_replacement(str(event['_id']))
                except Exception:
                    pass

            if expired_count:
                logger.info('check_expired_invitations: expired %d invitations', expired_count)

        except Exception as exc:
            logger.error('check_expired_invitations error: %s', exc)


def auto_close_recruiting_events(app):
    """
    For events whose confirmation_deadline has passed, check confirmed worker
    count and transition status to 'fully_booked' or 'partially_filled'.
    """
    with app.app_context():
        try:
            from app.extensions import mongo

            now = datetime.utcnow()

            recruiting_events = list(mongo.db.events.find(
                {
                    'confirmation_deadline': {'$lt': now},
                    'status': {'$in': ['recruiting', 'partially_filled']},
                }
            ))

            for event in recruiting_events:
                required = int(event.get('workers_required', 0))
                confirmed = mongo.db.bookings.count_documents(
                    {'event_id': event['_id'], 'status': 'confirmed'}
                )

                new_status = 'fully_booked' if confirmed >= required else 'partially_filled'
                mongo.db.events.update_one(
                    {'_id': event['_id']},
                    {
                        '$set': {
                            'status': new_status,
                            'confirmed_workers': confirmed,
                            'updated_at': now,
                        }
                    }
                )
                logger.info(
                    'auto_close_recruiting_events: event %s → %s (%d/%d)',
                    event.get('event_id', event['_id']), new_status, confirmed, required
                )

        except Exception as exc:
            logger.error('auto_close_recruiting_events error: %s', exc)


def mark_ongoing_events(app):
    """
    Transition fully_booked or partially_filled events to 'ongoing'
    once their start_time is in the past.
    """
    with app.app_context():
        try:
            from app.extensions import mongo

            now = datetime.utcnow()

            result = mongo.db.events.update_many(
                {
                    'status': {'$in': ['fully_booked', 'partially_filled']},
                    'start_time': {'$lte': now},
                },
                {
                    '$set': {
                        'status': 'ongoing',
                        'updated_at': now,
                    }
                }
            )
            if result.modified_count:
                logger.info('mark_ongoing_events: %d events set to ongoing', result.modified_count)

        except Exception as exc:
            logger.error('mark_ongoing_events error: %s', exc)


def mark_completed_events(app):
    """
    Transition 'ongoing' events to 'completed' once their end_time is in the
    past. Triggers salary calculation for each completed event.
    """
    with app.app_context():
        try:
            from app.extensions import mongo
            from app.services.salary_service import calculate_event_salary

            now = datetime.utcnow()

            ongoing_past_end = list(mongo.db.events.find(
                {
                    'status': 'ongoing',
                    'end_time': {'$lte': now},
                }
            ))

            for event in ongoing_past_end:
                mongo.db.events.update_one(
                    {'_id': event['_id']},
                    {'$set': {'status': 'completed', 'updated_at': now}}
                )
                try:
                    records = calculate_event_salary(event['_id'])
                    logger.info(
                        'mark_completed_events: event %s completed, %d salary records created',
                        event.get('event_id', event['_id']), len(records)
                    )
                except Exception as sal_err:
                    logger.error(
                        'Salary calculation failed for event %s: %s',
                        event['_id'], sal_err
                    )

        except Exception as exc:
            logger.error('mark_completed_events error: %s', exc)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register_jobs(scheduler):
    """
    Register all APScheduler background jobs.

    Called once during app initialisation (see app/__init__.py).
    Uses the scheduler's add_job API so we can pass the Flask app instance
    for context in each job.
    """
    from flask import current_app

    app = current_app._get_current_object()

    # Job 1: check for expired invitations — every 30 minutes
    scheduler.add_job(
        id='check_expired_invitations',
        func=check_expired_invitations,
        args=[app],
        trigger='interval',
        minutes=30,
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Job 2: auto-close recruiting events — every hour
    scheduler.add_job(
        id='auto_close_recruiting_events',
        func=auto_close_recruiting_events,
        args=[app],
        trigger='interval',
        hours=1,
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Job 3: mark events as ongoing — every 15 minutes
    scheduler.add_job(
        id='mark_ongoing_events',
        func=mark_ongoing_events,
        args=[app],
        trigger='interval',
        minutes=15,
        replace_existing=True,
        misfire_grace_time=60,
    )

    # Job 4: mark events as completed — every 15 minutes
    scheduler.add_job(
        id='mark_completed_events',
        func=mark_completed_events,
        args=[app],
        trigger='interval',
        minutes=15,
        replace_existing=True,
        misfire_grace_time=60,
    )

    logger.info('APScheduler jobs registered: %d jobs', 4)

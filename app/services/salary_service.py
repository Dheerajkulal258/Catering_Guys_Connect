"""
Salary service for Catering Guys Connect.
Calculates per-event worker salaries and provides reporting statistics.
"""
import logging
from datetime import datetime
from bson import ObjectId
from app.extensions import mongo

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _to_oid(value):
    """Convert string to ObjectId; return as-is if already ObjectId."""
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(value)
    except Exception:
        return value


# ---------------------------------------------------------------------------
# Core calculations
# ---------------------------------------------------------------------------

def calculate_worker_salary(worker_id, event_id):
    """
    Calculate the salary owed to a single worker for a given event.

    Priority:
    1. event.salary_per_worker (flat rate per worker set on the event)
    2. Worker's own hourly_salary × hours_worked  (if salary_type == 'hourly')
    3. Worker's daily_salary

    :returns: float amount (rounded to 2 dp)
    """
    worker_oid = _to_oid(worker_id)
    event_oid = _to_oid(event_id)

    event = mongo.db.events.find_one({'_id': event_oid}) or {}
    worker = mongo.db.workers.find_one({'_id': worker_oid}) or {}
    attendance = mongo.db.attendance.find_one(
        {'event_id': event_oid, 'worker_id': worker_oid}
    ) or {}

    base_rate = float(event.get('salary_per_worker', 0))
    hours = float(attendance.get('hours_worked', 0))

    if base_rate > 0:
        return round(base_rate, 2)

    salary_type = worker.get('salary_type', 'daily')
    if salary_type == 'hourly' and hours > 0:
        return round(float(worker.get('hourly_salary', 0)) * hours, 2)

    return round(float(worker.get('daily_salary', 0)), 2)


def calculate_event_salary(event_id):
    """
    Create pending salary records for all confirmed workers of an event.
    Skips workers who already have a salary record for this event.

    :param event_id: str or ObjectId
    :returns: list of ObjectIds (newly created + pre-existing salary record _ids)
    """
    try:
        event_oid = _to_oid(event_id)
        event = mongo.db.events.find_one({'_id': event_oid})
        if not event:
            logger.warning('calculate_event_salary: event %s not found', event_id)
            return []

        confirmed_bookings = list(mongo.db.bookings.find(
            {'event_id': event_oid, 'status': {'$in': ['confirmed', 'completed']}}
        ))
        attendances = {
            a['worker_id']: a
            for a in mongo.db.attendance.find({'event_id': event_oid})
        }

        # Merge worker IDs from accepted/completed bookings + non-absent attendance records
        worker_ids = {b['worker_id'] for b in confirmed_bookings}
        for wid, att in attendances.items():
            if att.get('status') != 'absent':
                worker_ids.add(wid)

        base_rate = float(event.get('salary_per_worker', 0))
        records = []

        for w_id in worker_ids:
            att = attendances.get(w_id, {})
            if att.get('status') == 'absent':
                continue
            # Skip if already exists
            existing = mongo.db.salary.find_one({'event_id': event_oid, 'worker_id': w_id})
            if existing:
                records.append(existing['_id'])
                continue

            hours = float(att.get('hours_worked') or 0)

            worker = mongo.db.workers.find_one({'_id': w_id}) or {}
            salary_type = worker.get('salary_type', 'daily')

            if base_rate > 0:
                amount = base_rate
                s_type = 'flat'
            elif salary_type == 'hourly' and hours > 0:
                amount = float(worker.get('hourly_salary', 0)) * hours
                s_type = 'hourly'
            else:
                amount = float(worker.get('daily_salary', 0))
                s_type = 'daily'

            salary_doc = {
                'event_id': event_oid,
                'worker_id': w_id,
                'amount': round(amount, 2),
                'hours_worked': hours,
                'salary_type': s_type,
                'status': 'pending',
                'payment_method': None,
                'transaction_id': None,
                'notes': '',
                'paid_at': None,
                'payment_date': None,
                'created_at': datetime.utcnow(),
                'updated_at': datetime.utcnow(),
            }
            res = mongo.db.salary.insert_one(salary_doc)
            records.append(res.inserted_id)
            logger.info('Salary record created: event=%s worker=%s amount=%.2f',
                        event_oid, w_id, amount)

        return records

    except Exception as exc:
        logger.error('calculate_event_salary error: %s', exc)
        return []


# Alias used by older code / scheduler
calculate_event_salaries = calculate_event_salary


def get_salary_stats():
    """
    Return aggregate salary statistics for the admin dashboard.

    :returns: dict with keys:
        - total_paid   (float)
        - total_pending (float)
        - total_cancelled (float)
        - by_month     (list of {'month': str, 'paid': float, 'pending': float})
    """
    try:
        pipeline_totals = [
            {
                '$group': {
                    '_id': '$status',
                    'total': {'$sum': '$amount'},
                    'count': {'$sum': 1},
                }
            }
        ]
        totals_raw = list(mongo.db.salary.aggregate(pipeline_totals))
        totals = {row['_id']: row['total'] for row in totals_raw}

        # Monthly breakdown (last 12 months)
        pipeline_monthly = [
            {
                '$group': {
                    '_id': {
                        'year': {'$year': '$created_at'},
                        'month': {'$month': '$created_at'},
                        'status': '$status',
                    },
                    'total': {'$sum': '$amount'},
                }
            },
            {'$sort': {'_id.year': 1, '_id.month': 1}},
        ]
        monthly_raw = list(mongo.db.salary.aggregate(pipeline_monthly))

        # Pivot into a dict keyed by "YYYY-MM"
        monthly_pivot = {}
        for row in monthly_raw:
            yr = row['_id']['year']
            mo = row['_id']['month']
            st = row['_id']['status']
            key = f'{yr}-{mo:02d}'
            if key not in monthly_pivot:
                monthly_pivot[key] = {'month': key, 'paid': 0.0, 'pending': 0.0}
            if st == 'paid':
                monthly_pivot[key]['paid'] += row['total']
            elif st == 'pending':
                monthly_pivot[key]['pending'] += row['total']

        by_month = sorted(monthly_pivot.values(), key=lambda x: x['month'])

        return {
            'total_paid': round(totals.get('paid', 0.0), 2),
            'total_pending': round(totals.get('pending', 0.0), 2),
            'total_cancelled': round(totals.get('cancelled', 0.0), 2),
            'by_month': by_month,
        }

    except Exception as exc:
        logger.error('get_salary_stats error: %s', exc)
        return {
            'total_paid': 0.0,
            'total_pending': 0.0,
            'total_cancelled': 0.0,
            'by_month': [],
        }


def mark_salary_paid(salary_id, notes='', payment_method='Cash', payout_account='', transaction_id=''):
    """
    Mark a salary record as paid.

    :param salary_id: str or ObjectId
    :param notes: optional payment notes
    :param payment_method: e.g. 'Cash', 'Bank Transfer', 'UPI'
    :param payout_account: worker bank account number or UPI ID used
    :param transaction_id: optional reference number
    :returns: (True, 'message') or (False, 'error message')
    """
    try:
        salary_oid = _to_oid(salary_id)
        salary = mongo.db.salary.find_one({'_id': salary_oid})
        if not salary:
            return False, 'Salary record not found'

        now = datetime.utcnow()
        mongo.db.salary.update_one(
            {'_id': salary_oid},
            {
                '$set': {
                    'status': 'paid',
                    'payment_method': payment_method or 'Cash',
                    'payout_account': payout_account or '',
                    'transaction_id': transaction_id or '',
                    'notes': notes or '',
                    'paid_at': now,
                    'payment_date': now,
                    'updated_at': now,
                }
            }
        )

        # Update worker lifetime stats
        try:
            mongo.db.workers.update_one(
                {'_id': salary['worker_id']},
                {
                    '$inc': {
                        'total_earnings': float(salary.get('amount', 0)),
                        'total_hours': float(salary.get('hours_worked', 0)),
                    }
                }
            )
        except Exception as we:
            logger.warning('Worker stats update failed for salary %s: %s', salary_id, we)

        return True, 'Payment recorded successfully'

    except Exception as exc:
        logger.error('mark_salary_paid error: %s', exc)
        return False, str(exc)


# Alias for older code
def process_salary_payment(salary_id, payment_method, notes='', payout_account='', transaction_id=''):
    return mark_salary_paid(
        salary_id,
        notes=notes,
        payment_method=payment_method,
        payout_account=payout_account,
        transaction_id=transaction_id,
    )

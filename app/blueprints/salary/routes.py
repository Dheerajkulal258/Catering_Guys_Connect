from datetime import datetime
from bson import ObjectId
from flask import flash, jsonify, redirect, render_template, request, url_for

from app.blueprints.admin.routes import admin_required
from app.blueprints.salary import salary_bp
from app.extensions import mongo
from app.services.notification import create_in_app_notification
from app.services.salary_service import (
    calculate_event_salary,
    get_salary_stats,
    mark_salary_paid,
)


@salary_bp.route('/')
@admin_required
def list_salary():
    status_filter = request.args.get('status', '').strip()
    q = request.args.get('q', '').strip()
    date_from = request.args.get('date_from', '').strip()
    date_to = request.args.get('date_to', '').strip()

    query = {}
    if status_filter:
        query['status'] = status_filter

    if date_from or date_to:
        created_q = {}
        try:
            if date_from:
                created_q['$gte'] = datetime.strptime(date_from, '%Y-%m-%d')
            if date_to:
                created_q['$lte'] = datetime.strptime(date_to, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            if created_q:
                query['created_at'] = created_q
        except ValueError:
            pass

    if q:
        matched_workers = list(mongo.db.workers.find({
            '$or': [
                {'full_name': {'$regex': q, '$options': 'i'}},
                {'worker_id': {'$regex': q, '$options': 'i'}},
                {'phone': {'$regex': q, '$options': 'i'}},
            ]
        }, {'_id': 1}))
        query['worker_id'] = {'$in': [w['_id'] for w in matched_workers]}

    records = list(mongo.db.salary.find(query).sort('created_at', -1))
    for s in records:
        s['worker'] = mongo.db.workers.find_one({'_id': s.get('worker_id')}) or {}
        s['event'] = mongo.db.events.find_one({'_id': s.get('event_id')}) or {}

    stats = get_salary_stats()
    events_for_calc = list(mongo.db.events.find(
        {'status': {'$in': ['ongoing', 'completed', 'fully_booked', 'partially_filled']}},
        {'name': 1, 'date': 1}
    ).sort('date', -1).limit(30))

    return render_template(
        'admin/salary/list.html',
        records=records,
        stats=stats,
        events_for_calc=events_for_calc,
        filters={
            'status': status_filter,
            'q': q,
            'date_from': date_from,
            'date_to': date_to,
        },
    )


@salary_bp.route('/<salary_id>')
@admin_required
def salary_detail(salary_id):
    try:
        salary = mongo.db.salary.find_one({'_id': ObjectId(salary_id)})
    except Exception:
        salary = None

    if not salary:
        flash('Salary record not found.', 'warning')
        return redirect(url_for('salary.list_salary'))

    salary['worker'] = mongo.db.workers.find_one({'_id': salary.get('worker_id')}) or {}
    salary['event'] = mongo.db.events.find_one({'_id': salary.get('event_id')}) or {}
    return render_template('admin/salary/detail.html', salary=salary)


@salary_bp.route('/<salary_id>/pay', methods=['POST'])
@admin_required
def pay_salary(salary_id):
    payment_method = request.form.get('payment_method', 'Cash').strip()
    payout_account = request.form.get('payout_account', '').strip()
    transaction_id = request.form.get('transaction_id', '').strip()
    notes = request.form.get('notes', '').strip()

    try:
        sal_doc = mongo.db.salary.find_one({'_id': ObjectId(salary_id)})
    except Exception:
        sal_doc = None

    ok, msg = mark_salary_paid(
        salary_id,
        notes=notes,
        payment_method=payment_method,
        payout_account=payout_account,
        transaction_id=transaction_id,
    )

    if ok and sal_doc:
        event = mongo.db.events.find_one({'_id': sal_doc.get('event_id')}) or {}
        create_in_app_notification(
            worker_id=sal_doc['worker_id'],
            notif_type='salary_paid',
            title='Salary Paid',
            message=f"Payment of ₹{sal_doc.get('amount', 0):,.2f} for '{event.get('name', 'Event')}' has been processed via {payment_method}.",
            event_id=sal_doc.get('event_id'),
        )

    flash(msg, 'success' if ok else 'danger')
    return redirect(request.referrer or url_for('salary.list_salary'))


@salary_bp.route('/calculate/<event_id>', methods=['POST'])
@admin_required
def calculate_for_event(event_id):
    records = calculate_event_salary(event_id)
    flash(f'Processed salary calculation: {len(records)} record(s) ready.', 'success')
    return redirect(request.referrer or url_for('salary.list_salary'))


@salary_bp.route('/stats')
@admin_required
def salary_stats():
    return jsonify(get_salary_stats())

from flask import render_template, request, send_file

from app.blueprints.admin.routes import admin_required
from app.blueprints.reports import reports_bp
from app.extensions import mongo
from app.services.report_service import (
    generate_attendance_excel,
    generate_events_excel,
    generate_events_pdf,
    generate_salary_excel,
    generate_salary_pdf,
    generate_workers_excel,
    generate_workers_pdf,
)
from app.services.salary_service import get_salary_stats

EXCEL_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
PDF_MIME = 'application/pdf'


@reports_bp.route('/')
@admin_required
def reports_dashboard():
    summary = {
        'total_workers': mongo.db.workers.count_documents({}),
        'active_workers': mongo.db.workers.count_documents({'status': 'active'}),
        'total_events': mongo.db.events.count_documents({}),
        'completed_events': mongo.db.events.count_documents({'status': 'completed'}),
        'total_attendance': mongo.db.attendance.count_documents({}),
        'salary_stats': get_salary_stats(),
    }
    return render_template('admin/reports/index.html', summary=summary)


@reports_bp.route('/workers/excel')
@admin_required
def workers_excel():
    filters = {
        'status': request.args.get('status', '').strip(),
        'city': request.args.get('city', '').strip(),
    }
    buf = generate_workers_excel(filters)
    return send_file(buf, mimetype=EXCEL_MIME, as_attachment=True, download_name='workers_report.xlsx')


@reports_bp.route('/workers/pdf')
@admin_required
def workers_pdf():
    filters = {
        'status': request.args.get('status', '').strip(),
        'city': request.args.get('city', '').strip(),
    }
    buf = generate_workers_pdf(filters)
    return send_file(buf, mimetype=PDF_MIME, as_attachment=True, download_name='workers_report.pdf')


@reports_bp.route('/events/excel')
@admin_required
def events_excel():
    filters = {
        'status': request.args.get('status', '').strip(),
        'date_from': request.args.get('date_from', '').strip(),
        'date_to': request.args.get('date_to', '').strip(),
    }
    buf = generate_events_excel(filters)
    return send_file(buf, mimetype=EXCEL_MIME, as_attachment=True, download_name='events_report.xlsx')


@reports_bp.route('/events/pdf')
@admin_required
def events_pdf():
    filters = {
        'status': request.args.get('status', '').strip(),
        'date_from': request.args.get('date_from', '').strip(),
        'date_to': request.args.get('date_to', '').strip(),
    }
    buf = generate_events_pdf(filters)
    return send_file(buf, mimetype=PDF_MIME, as_attachment=True, download_name='events_report.pdf')


@reports_bp.route('/salary/excel')
@admin_required
def salary_excel():
    filters = {'status': request.args.get('status', '').strip()}
    buf = generate_salary_excel(filters)
    return send_file(buf, mimetype=EXCEL_MIME, as_attachment=True, download_name='salary_report.xlsx')


@reports_bp.route('/salary/pdf')
@admin_required
def salary_pdf():
    filters = {'status': request.args.get('status', '').strip()}
    buf = generate_salary_pdf(filters)
    return send_file(buf, mimetype=PDF_MIME, as_attachment=True, download_name='salary_report.pdf')


@reports_bp.route('/attendance/excel')
@admin_required
def attendance_excel():
    filters = {'event_id': request.args.get('event_id', '').strip()}
    buf = generate_attendance_excel(filters)
    return send_file(buf, mimetype=EXCEL_MIME, as_attachment=True, download_name='attendance_report.xlsx')

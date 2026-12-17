"""
Report generation service for Catering Guys Connect.
All public functions return a BytesIO object ready to pass to Flask's send_file().
"""
import io
import logging
from datetime import datetime
from bson import ObjectId

from app.extensions import mongo

# Excel
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

# PDF
from reportlab.lib.pagesizes import A4, letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

logger = logging.getLogger(__name__)

# Shared style constants
HEADER_FILL_HEX = '1A1A2E'
HEADER_FONT_COLOR = 'FFFFFF'
ACCENT_COLOR = colors.HexColor('#FF6B35')
DARK_COLOR = colors.HexColor('#1a1a2e')
LIGHT_ROW = colors.HexColor('#f9f9f9')


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _apply_excel_header_style(ws, num_cols):
    """Bold white-on-dark header row for an openpyxl worksheet."""
    fill = PatternFill(start_color=HEADER_FILL_HEX, end_color=HEADER_FILL_HEX, fill_type='solid')
    font = Font(name='Calibri', size=11, bold=True, color=HEADER_FONT_COLOR)
    for col_idx in range(1, num_cols + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal='center', vertical='center')


def _auto_col_widths(ws):
    """Auto-size column widths based on content."""
    for col in ws.columns:
        max_len = max((len(str(cell.value or '')) for cell in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = max(max_len + 3, 12)


def _pdf_title_style(styles, name='ReportTitle'):
    return ParagraphStyle(
        name,
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=16,
        textColor=ACCENT_COLOR,
        spaceAfter=8,
    )


def _pdf_table_style(header_color=None):
    hc = header_color or DARK_COLOR
    return TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), hc),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
        ('TOPPADDING', (0, 0), (-1, 0), 6),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e0e0e0')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, LIGHT_ROW]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ])


def _generated_line():
    return f"Generated on {datetime.utcnow().strftime('%d %b %Y, %I:%M %p UTC')}"


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------

def generate_workers_excel(filters=None):
    """
    Generate an Excel workbook of workers.

    Columns: Worker ID, Name, Phone, City, Skills, Status, Total Events, Total Earnings

    :param filters: dict – optional keys: status, city
    :returns: BytesIO
    """
    filters = filters or {}
    query = {}
    if filters.get('status'):
        query['status'] = filters['status']
    if filters.get('city'):
        query['city'] = {'$regex': filters['city'], '$options': 'i'}

    workers = list(mongo.db.workers.find(query).sort('worker_id', 1))

    wb = Workbook()
    ws = wb.active
    ws.title = 'Workers'

    headers = [
        'Worker ID', 'Full Name', 'Phone', 'WhatsApp', 'Email',
        'City', 'Skills', 'Salary Type', 'Daily Rate (₹)', 'Hourly Rate (₹)',
        'Status', 'Availability', 'Total Events', 'Total Earnings (₹)', 'Joined',
    ]
    ws.append(headers)
    _apply_excel_header_style(ws, len(headers))

    for w in workers:
        skills_str = ', '.join(w.get('skills', []))
        joined = w.get('joining_date') or w.get('created_at')
        joined_str = joined.strftime('%Y-%m-%d') if hasattr(joined, 'strftime') else str(joined or '')
        ws.append([
            w.get('worker_id', ''),
            w.get('full_name', ''),
            w.get('phone', ''),
            w.get('whatsapp', ''),
            w.get('email', ''),
            w.get('city', ''),
            skills_str,
            w.get('salary_type', 'daily'),
            float(w.get('daily_salary', 0)),
            float(w.get('hourly_salary', 0)),
            w.get('status', 'active'),
            w.get('availability', 'available'),
            int(w.get('total_events', 0)),
            float(w.get('total_earnings', 0)),
            joined_str,
        ])

    _auto_col_widths(ws)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def generate_workers_pdf(filters=None):
    """
    Generate a PDF directory of workers.

    :param filters: dict – optional keys: status, city
    :returns: BytesIO
    """
    filters = filters or {}
    query = {}
    if filters.get('status'):
        query['status'] = filters['status']
    if filters.get('city'):
        query['city'] = {'$regex': filters['city'], '$options': 'i'}

    workers = list(mongo.db.workers.find(query).sort('worker_id', 1))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            rightMargin=30, leftMargin=30,
                            topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph('Catering Guys Connect — Workers Directory', _pdf_title_style(styles)),
        Paragraph(_generated_line(), styles['Normal']),
        Spacer(1, 14),
    ]

    data = [['Worker ID', 'Name', 'Phone', 'City', 'Skills', 'Daily Rate', 'Status']]
    for w in workers:
        skills_str = ', '.join(w.get('skills', []))[:25]
        data.append([
            w.get('worker_id', 'N/A'),
            w.get('full_name', 'N/A')[:20],
            w.get('phone', 'N/A'),
            w.get('city', 'N/A'),
            skills_str,
            f"\u20b9{float(w.get('daily_salary', 0)):,.0f}",
            w.get('status', 'active').title(),
        ])

    table = Table(data, colWidths=[68, 100, 80, 70, 110, 55, 52])
    table.setStyle(_pdf_table_style())
    elements.append(table)
    elements.append(Spacer(1, 10))
    elements.append(Paragraph(f'<b>Total Workers: {len(workers)}</b>', styles['Normal']))

    doc.build(elements)
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

def generate_events_excel(filters=None):
    """
    Generate an Excel workbook of events.

    Columns: Event Name, Customer, Date, Location, Workers Required,
             Confirmed, Status, Salary

    :param filters: dict – optional keys: status, date_from, date_to
    :returns: BytesIO
    """
    filters = filters or {}
    query = {}
    if filters.get('status'):
        query['status'] = filters['status']
    date_q = {}
    if filters.get('date_from'):
        date_q['$gte'] = filters['date_from']
    if filters.get('date_to'):
        date_q['$lte'] = filters['date_to']
    if date_q:
        query['date'] = date_q

    events = list(mongo.db.events.find(query).sort('date', -1))

    wb = Workbook()
    ws = wb.active
    ws.title = 'Events'

    headers = [
        'Event ID', 'Event Name', 'Customer Name', 'Customer Phone',
        'Location', 'Address', 'Date', 'Start Time', 'End Time',
        'Service Type', 'Workers Required', 'Confirmed Workers',
        'Salary Per Worker (₹)', 'Status',
    ]
    ws.append(headers)
    _apply_excel_header_style(ws, len(headers))

    for e in events:
        confirmed = mongo.db.bookings.count_documents(
            {'event_id': e['_id'], 'status': 'confirmed'}
        )
        ws.append([
            e.get('event_id', ''),
            e.get('name', ''),
            e.get('customer_name', ''),
            e.get('customer_phone', ''),
            e.get('location', ''),
            e.get('address', ''),
            str(e.get('date', '')),
            e.get('start_time', ''),
            e.get('end_time', ''),
            e.get('service_type', ''),
            int(e.get('workers_required', 0)),
            confirmed,
            float(e.get('salary_per_worker', 0)),
            e.get('status', 'draft'),
        ])

    _auto_col_widths(ws)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def generate_events_pdf(filters=None):
    """
    Generate a formatted PDF report of events.

    :param filters: dict – optional keys: status, date_from, date_to
    :returns: BytesIO
    """
    filters = filters or {}
    query = {}
    if filters.get('status'):
        query['status'] = filters['status']
    date_q = {}
    if filters.get('date_from'):
        date_q['$gte'] = filters['date_from']
    if filters.get('date_to'):
        date_q['$lte'] = filters['date_to']
    if date_q:
        query['date'] = date_q

    events = list(mongo.db.events.find(query).sort('date', -1))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            rightMargin=30, leftMargin=30,
                            topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph('Catering Guys Connect — Events Report', _pdf_title_style(styles)),
        Paragraph(_generated_line(), styles['Normal']),
        Spacer(1, 14),
    ]

    data = [['Event ID', 'Event Name', 'Customer', 'Date', 'Location', 'Workers', 'Status']]
    for e in events:
        data.append([
            e.get('event_id', 'N/A'),
            e.get('name', 'N/A')[:20],
            e.get('customer_name', 'N/A')[:18],
            str(e.get('date', 'N/A')),
            e.get('location', 'N/A')[:18],
            str(e.get('workers_required', 0)),
            e.get('status', 'draft').replace('_', ' ').title(),
        ])

    table = Table(data, colWidths=[65, 110, 95, 75, 95, 45, 55])
    table.setStyle(_pdf_table_style())
    elements.append(table)
    elements.append(Spacer(1, 10))
    elements.append(Paragraph(f'<b>Total Events: {len(events)}</b>', styles['Normal']))

    doc.build(elements)
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# Salary
# ---------------------------------------------------------------------------

def generate_salary_excel(filters=None):
    """
    Generate an Excel workbook of salary records.

    Columns: Worker, Event, Amount, Type, Status, Date Paid

    :param filters: dict – optional keys: status
    :returns: BytesIO
    """
    filters = filters or {}
    query = {}
    if filters.get('status'):
        query['status'] = filters['status']

    salary_records = list(mongo.db.salary.find(query).sort('created_at', -1))

    wb = Workbook()
    ws = wb.active
    ws.title = 'Salary'

    headers = [
        'Worker ID', 'Worker Name', 'Event ID', 'Event Name',
        'Amount (₹)', 'Hours Worked', 'Salary Type', 'Status',
        'Payment Method', 'Transaction ID', 'Notes', 'Date Paid',
    ]
    ws.append(headers)
    _apply_excel_header_style(ws, len(headers))

    total_paid = 0.0
    total_pending = 0.0

    for s in salary_records:
        worker = mongo.db.workers.find_one({'_id': s.get('worker_id')}) or {}
        event = mongo.db.events.find_one({'_id': s.get('event_id')}) or {}
        amt = float(s.get('amount', 0))
        paid_at = s.get('paid_at') or s.get('payment_date')
        paid_str = paid_at.strftime('%Y-%m-%d %H:%M') if hasattr(paid_at, 'strftime') else str(paid_at or '')

        if s.get('status') == 'paid':
            total_paid += amt
        else:
            total_pending += amt

        ws.append([
            worker.get('worker_id', ''),
            worker.get('full_name', ''),
            event.get('event_id', ''),
            event.get('name', ''),
            amt,
            float(s.get('hours_worked', 0)),
            s.get('salary_type', 'daily'),
            s.get('status', 'pending'),
            s.get('payment_method') or '',
            s.get('transaction_id') or '',
            s.get('notes') or '',
            paid_str,
        ])

    # Summary row
    ws.append([])
    ws.append(['', '', '', 'TOTAL PAID', total_paid, '', '', '', '', '', '', ''])
    ws.append(['', '', '', 'TOTAL PENDING', total_pending, '', '', '', '', '', '', ''])

    _auto_col_widths(ws)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def generate_salary_pdf(filters=None):
    """
    Generate a PDF salary report with totals.

    :param filters: dict – optional keys: status
    :returns: BytesIO
    """
    filters = filters or {}
    query = {}
    if filters.get('status'):
        query['status'] = filters['status']

    salary_records = list(mongo.db.salary.find(query).sort('created_at', -1))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            rightMargin=30, leftMargin=30,
                            topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph('Catering Guys Connect — Salary & Payouts Report', _pdf_title_style(styles)),
        Paragraph(_generated_line(), styles['Normal']),
        Spacer(1, 14),
    ]

    data = [['Worker ID', 'Worker Name', 'Event', 'Amount (₹)', 'Hours', 'Status', 'Paid Via']]
    total_amount = 0.0

    for s in salary_records:
        worker = mongo.db.workers.find_one({'_id': s.get('worker_id')}) or {}
        event = mongo.db.events.find_one({'_id': s.get('event_id')}) or {}
        amt = float(s.get('amount', 0))
        total_amount += amt
        data.append([
            worker.get('worker_id', 'N/A'),
            worker.get('full_name', 'N/A')[:20],
            event.get('name', 'N/A')[:22],
            f'{amt:,.2f}',
            str(s.get('hours_worked', 0)),
            s.get('status', 'pending').title(),
            s.get('payment_method') or 'Pending',
        ])

    table = Table(data, colWidths=[68, 105, 115, 70, 38, 58, 70])
    table.setStyle(_pdf_table_style())
    elements.append(table)
    elements.append(Spacer(1, 12))
    elements.append(Paragraph(f'<b>Grand Total: \u20b9{total_amount:,.2f}</b>', styles['Normal']))

    doc.build(elements)
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# Attendance (bonus — already existed, kept here for completeness)
# ---------------------------------------------------------------------------

def generate_attendance_excel(filters=None):
    """
    Generate an Excel sheet of worker attendance records.

    :param filters: dict – optional keys: event_id
    :returns: BytesIO
    """
    filters = filters or {}
    query = {}
    if filters.get('event_id'):
        try:
            query['event_id'] = ObjectId(filters['event_id'])
        except Exception:
            query['event_id'] = filters['event_id']

    records = list(mongo.db.attendance.find(query).sort('checkin_time', -1))

    wb = Workbook()
    ws = wb.active
    ws.title = 'Attendance'

    headers = [
        'Event ID', 'Event Name', 'Worker ID', 'Worker Name',
        'Check-in Time', 'Check-out Time', 'Hours Worked', 'Method', 'Status',
    ]
    ws.append(headers)
    _apply_excel_header_style(ws, len(headers))

    for a in records:
        worker = mongo.db.workers.find_one({'_id': a.get('worker_id')}) or {}
        event = mongo.db.events.find_one({'_id': a.get('event_id')}) or {}
        checkin = a.get('checkin_time')
        checkout = a.get('checkout_time')
        ci_str = checkin.strftime('%Y-%m-%d %H:%M:%S') if hasattr(checkin, 'strftime') else str(checkin or '')
        co_str = checkout.strftime('%Y-%m-%d %H:%M:%S') if hasattr(checkout, 'strftime') else str(checkout or '')
        ws.append([
            event.get('event_id', ''),
            event.get('name', ''),
            worker.get('worker_id', ''),
            worker.get('full_name', ''),
            ci_str,
            co_str,
            a.get('hours_worked', 0),
            a.get('method', 'qr').upper(),
            a.get('status', 'checked_in'),
        ])

    _auto_col_widths(ws)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf

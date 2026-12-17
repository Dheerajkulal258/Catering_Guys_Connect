"""
manage.py — CLI management tool for Catering Guys Connect.

Usage:
    python manage.py init_db
    python manage.py create_admin --email admin@example.com --password Secret123 --name "Admin Name"
    python manage.py seed_workers
    python manage.py list_workers
    python manage.py list_events
"""
import os
import sys
import click
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

from app import create_app
from app.extensions import mongo
from werkzeug.security import generate_password_hash

app = create_app(os.environ.get('FLASK_ENV', 'development'))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _next_worker_id():
    """Generate the next sequential CGW-XXXXX worker ID."""
    last = mongo.db.workers.find_one(
        {'worker_id': {'$regex': r'^CGW-\d+$'}},
        sort=[('worker_id', -1)]
    )
    if not last or not last.get('worker_id'):
        return 'CGW-00001'
    try:
        num = int(last['worker_id'].replace('CGW-', ''))
        return f'CGW-{num + 1:05d}'
    except Exception:
        count = mongo.db.workers.count_documents({})
        return f'CGW-{count + 1:05d}'


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

@app.cli.command('init_db')
def init_db():
    """Create MongoDB indexes and ensure a default admin account exists."""
    with app.app_context():
        click.echo('Creating database indexes…')

        # Workers
        mongo.db.workers.create_index('email', unique=True, sparse=True)
        mongo.db.workers.create_index('phone', unique=True, sparse=True)
        mongo.db.workers.create_index('worker_id', unique=True)
        mongo.db.workers.create_index('status')
        mongo.db.workers.create_index('city')
        mongo.db.workers.create_index('skills')
        mongo.db.workers.create_index('availability')

        # Admins
        mongo.db.admins.create_index('email', unique=True)

        # Events
        mongo.db.events.create_index('event_id', unique=True)
        mongo.db.events.create_index('status')
        mongo.db.events.create_index('date')
        mongo.db.events.create_index('start_time')
        mongo.db.events.create_index('end_time')
        mongo.db.events.create_index('confirmation_deadline')

        # Bookings
        mongo.db.bookings.create_index(
            [('event_id', 1), ('worker_id', 1)], unique=True
        )
        mongo.db.bookings.create_index('status')
        mongo.db.bookings.create_index('worker_id')
        mongo.db.bookings.create_index('event_id')

        # Attendance
        mongo.db.attendance.create_index(
            [('event_id', 1), ('worker_id', 1)], unique=True
        )

        # Salary
        mongo.db.salary.create_index(
            [('event_id', 1), ('worker_id', 1)], unique=True
        )
        mongo.db.salary.create_index('status')

        # Notifications
        mongo.db.notifications.create_index('worker_id')
        mongo.db.notifications.create_index('read')
        mongo.db.notifications.create_index([('worker_id', 1), ('created_at', -1)])

        # Settings
        mongo.db.settings.create_index('key', unique=True)

        click.echo('✓ Indexes created.')

        # Ensure default admin
        admin_email = app.config.get('ADMIN_EMAIL', 'admin@cateringguy.com')
        admin_password = app.config.get('ADMIN_DEFAULT_PASSWORD', 'Admin@123456')
        existing = mongo.db.admins.find_one({'email': admin_email})
        if not existing:
            mongo.db.admins.insert_one({
                'name': 'Super Admin',
                'full_name': 'Super Admin',
                'email': admin_email,
                'password_hash': generate_password_hash(admin_password),
                'role': 'admin',
                'is_super_admin': True,
                'created_at': datetime.utcnow(),
                'last_login': None,
            })
            click.echo(f'✓ Default admin created: {admin_email}')
        else:
            click.echo(f'✓ Admin already exists: {admin_email}')

        click.echo('Database initialized successfully!')


@app.cli.command('create_admin')
@click.option('--email', prompt='Admin email', help='Admin email address')
@click.option('--password', prompt=True, hide_input=True,
              confirmation_prompt=True, help='Admin password')
@click.option('--name', prompt='Admin full name', default='Admin',
              help='Admin full name')
def create_admin(email, password, name):
    """Create a new admin account."""
    with app.app_context():
        existing = mongo.db.admins.find_one({'email': email})
        if existing:
            click.echo(f'✗ Admin with email "{email}" already exists.', err=True)
            sys.exit(1)

        result = mongo.db.admins.insert_one({
            'name': name,
            'full_name': name,
            'email': email,
            'password_hash': generate_password_hash(password),
            'role': 'admin',
            'is_super_admin': False,
            'created_at': datetime.utcnow(),
            'last_login': None,
        })
        click.echo(f'✓ Admin "{name}" <{email}> created. ID: {result.inserted_id}')


@app.cli.command('seed_workers')
def seed_workers():
    """Insert 5 sample workers for testing/demo purposes."""
    with app.app_context():
        sample_workers = [
            {
                'full_name': 'Rahul Sharma',
                'phone': '+919876543210',
                'whatsapp': '+919876543210',
                'email': 'rahul.sharma@example.com',
                'city': 'Bangalore',
                'address': '12 MG Road, Bangalore',
                'skills': ['Serving', 'Food Service', 'Customer Service'],
                'experience': '2 years',
                'preferred_location': 'Bangalore',
                'daily_salary': 1500,
                'hourly_salary': 200,
                'salary_type': 'daily',
            },
            {
                'full_name': 'Priya Patel',
                'phone': '+919876543211',
                'whatsapp': '+919876543211',
                'email': 'priya.patel@example.com',
                'city': 'Mumbai',
                'address': '45 Andheri West, Mumbai',
                'skills': ['Bartending', 'Event Coordination'],
                'experience': '3 years',
                'preferred_location': 'Mumbai',
                'daily_salary': 1800,
                'hourly_salary': 250,
                'salary_type': 'daily',
            },
            {
                'full_name': 'Suresh Kumar',
                'phone': '+919876543212',
                'whatsapp': '+919876543212',
                'email': 'suresh.kumar@example.com',
                'city': 'Delhi',
                'address': '78 Karol Bagh, Delhi',
                'skills': ['Cooking', 'Food Preparation', 'Kitchen Management'],
                'experience': '5 years',
                'preferred_location': 'Delhi',
                'daily_salary': 2000,
                'hourly_salary': 300,
                'salary_type': 'hourly',
            },
            {
                'full_name': 'Meena Reddy',
                'phone': '+919876543213',
                'whatsapp': '+919876543213',
                'email': 'meena.reddy@example.com',
                'city': 'Hyderabad',
                'address': '23 Banjara Hills, Hyderabad',
                'skills': ['Hostess', 'Reception', 'Customer Service'],
                'experience': '1 year',
                'preferred_location': 'Hyderabad',
                'daily_salary': 1200,
                'hourly_salary': 150,
                'salary_type': 'daily',
            },
            {
                'full_name': 'Arjun Singh',
                'phone': '+919876543214',
                'whatsapp': '+919876543214',
                'email': 'arjun.singh@example.com',
                'city': 'Chennai',
                'address': '56 Anna Nagar, Chennai',
                'skills': ['Serving', 'Wine Service', 'Event Setup'],
                'experience': '4 years',
                'preferred_location': 'Chennai',
                'daily_salary': 1700,
                'hourly_salary': 220,
                'salary_type': 'daily',
            },
        ]

        inserted = 0
        skipped = 0
        for w in sample_workers:
            if mongo.db.workers.find_one({'email': w['email']}):
                skipped += 1
                continue
            w.update({
                'worker_id': _next_worker_id(),
                'password_hash': generate_password_hash('Worker@123'),
                'status': 'active',
                'availability': 'available',
                'profile_picture': None,
                'joining_date': datetime.utcnow(),
                'total_events': 0,
                'total_hours': 0,
                'total_earnings': 0,
                'created_at': datetime.utcnow(),
                'updated_at': datetime.utcnow(),
            })
            mongo.db.workers.insert_one(w)
            inserted += 1
            click.echo(f"  + {w['worker_id']} — {w['full_name']}")

        click.echo(f'✓ Seeded {inserted} workers ({skipped} already existed).')


@app.cli.command('list_workers')
@click.option('--status', default=None, help='Filter by status (active/inactive)')
@click.option('--limit', default=50, help='Max rows to display')
def list_workers(status, limit):
    """List all workers in the database."""
    with app.app_context():
        query = {}
        if status:
            query['status'] = status
        workers = list(mongo.db.workers.find(query).sort('worker_id', 1).limit(limit))
        if not workers:
            click.echo('No workers found.')
            return
        click.echo(f'\n{"Worker ID":<12} {"Name":<24} {"Phone":<16} {"City":<14} {"Status":<10} {"Avail":<12}')
        click.echo('-' * 90)
        for w in workers:
            click.echo(
                f"{w.get('worker_id', ''):<12} "
                f"{w.get('full_name', ''):<24} "
                f"{w.get('phone', ''):<16} "
                f"{w.get('city', ''):<14} "
                f"{w.get('status', ''):<10} "
                f"{w.get('availability', ''):<12}"
            )
        click.echo(f'\nTotal: {len(workers)} worker(s)')


@app.cli.command('list_events')
@click.option('--status', default=None, help='Filter by status')
@click.option('--limit', default=50, help='Max rows to display')
def list_events(status, limit):
    """List all events in the database."""
    with app.app_context():
        query = {}
        if status:
            query['status'] = status
        events = list(mongo.db.events.find(query).sort('date', -1).limit(limit))
        if not events:
            click.echo('No events found.')
            return
        click.echo(f'\n{"Event ID":<12} {"Name":<28} {"Date":<12} {"Location":<18} {"Workers":<9} {"Status"}')
        click.echo('-' * 95)
        for e in events:
            click.echo(
                f"{e.get('event_id', ''):<12} "
                f"{e.get('name', '')[:26]:<28} "
                f"{str(e.get('date', '')):<12} "
                f"{e.get('location', '')[:16]:<18} "
                f"{e.get('workers_required', 0):<9} "
                f"{e.get('status', 'draft')}"
            )
        click.echo(f'\nTotal: {len(events)} event(s)')


if __name__ == '__main__':
    app.run()

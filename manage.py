from app import create_app
from app.extensions import mongo
from werkzeug.security import generate_password_hash
from datetime import datetime
import click
import os

app = create_app()


@app.cli.command('init_db')
def init_db():
    """Initialize database indexes."""
    with app.app_context():
        # workers
        mongo.db.workers.create_index('email', unique=True)
        mongo.db.workers.create_index('phone', unique=True)
        mongo.db.workers.create_index('worker_id', unique=True)
        mongo.db.workers.create_index('status')
        mongo.db.workers.create_index('city')
        mongo.db.workers.create_index('skills')
        # admins
        mongo.db.admins.create_index('email', unique=True)
        # events
        mongo.db.events.create_index('event_id', unique=True)
        mongo.db.events.create_index('status')
        mongo.db.events.create_index('date')
        # bookings
        mongo.db.bookings.create_index([('event_id', 1), ('worker_id', 1)], unique=True)
        mongo.db.bookings.create_index('status')
        # attendance
        mongo.db.attendance.create_index([('event_id', 1), ('worker_id', 1)], unique=True)
        # notifications
        mongo.db.notifications.create_index('worker_id')
        mongo.db.notifications.create_index('status')
        click.echo('Database initialized successfully!')


@app.cli.command('create_admin')
@click.option('--name', prompt='Admin Name', help='Admin full name')
@click.option('--email', prompt='Admin Email', help='Admin email address')
@click.option('--password', prompt=True, hide_input=True,
              confirmation_prompt=True, help='Admin password')
def create_admin(name, email, password):
    """Create an admin account."""
    with app.app_context():
        existing = mongo.db.admins.find_one({'email': email})
        if existing:
            click.echo('Admin with email ' + email + ' already exists!')
            return
        admin = {
            'name': name,
            'email': email,
            'password_hash': generate_password_hash(password),
            'role': 'admin',
            'is_super_admin': True,
            'created_at': datetime.utcnow(),
            'last_login': None,
        }
        result = mongo.db.admins.insert_one(admin)
        click.echo('Admin created successfully! ID: ' + str(result.inserted_id))


@app.cli.command('seed_data')
def seed_data():
    """Seed sample data for testing."""
    with app.app_context():
        sample_workers = [
            {
                'worker_id': 'CGW-00001',
                'full_name': 'Rahul Sharma',
                'phone': '+919876543210',
                'whatsapp': '+919876543210',
                'email': 'rahul@example.com',
                'password_hash': generate_password_hash('Worker@123'),
                'address': '123 MG Road',
                'city': 'Bangalore',
                'skills': ['Serving', 'Food Service', 'Customer Service'],
                'experience': '2 years',
                'preferred_location': 'Bangalore',
                'daily_salary': 1500,
                'hourly_salary': 200,
                'salary_type': 'daily',
                'status': 'active',
                'availability': 'available',
                'profile_picture': None,
                'joining_date': datetime.utcnow(),
                'total_events': 0,
                'total_hours': 0,
                'created_at': datetime.utcnow(),
                'updated_at': datetime.utcnow(),
            }
        ]
        for w in sample_workers:
            if not mongo.db.workers.find_one({'email': w['email']}):
                mongo.db.workers.insert_one(w)
        click.echo('Sample data seeded successfully!')


if __name__ == '__main__':
    app.run()

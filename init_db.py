#!/usr/bin/env python3
"""Initialize database and create default admin user.

Run once after deployment:
    python init_db.py

Default credentials are set to placeholder values — change immediately after first login.
"""
from app import app, db
from models import User

with app.app_context():
    db.create_all()
    print("Tables created.")

    if not User.query.filter_by(username='admin').first():
        u = User(username='admin', email='admin@your-institution.edu',
                 full_name='System Administrator', department='ITD', role='admin')
        u.set_password('CHANGE_ME_IMMEDIATELY')
        db.session.add(u)

    # Create default role accounts — update passwords before going live
    defaults = [
        ('records_officer',     'records@your-institution.edu',     'Records Officer',     'ITD', 'records'),
        ('dispatch_officer',    'dispatch@your-institution.edu',    'Dispatch Officer',    'ITD', 'dispatch'),
        ('finance_officer',     'finance@your-institution.edu',     'Finance Officer',     'ITD', 'finance'),
        ('procurement_officer', 'procurement@your-institution.edu', 'Procurement Officer', 'ITD', 'procurement'),
    ]
    for uname, email, fname, dept, role in defaults:
        if not User.query.filter_by(username=uname).first():
            u = User(username=uname, email=email, full_name=fname, department=dept, role=role)
            u.set_password('CHANGE_ME_IMMEDIATELY')
            db.session.add(u)

    db.session.commit()
    print("Default users created.")
    print()
    print("IMPORTANT: Change all default passwords before going live!")
    print("  Admin panel → Users → edit each account")

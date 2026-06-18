from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
import bcrypt

db = SQLAlchemy()

# ── Roles ──────────────────────────────────────────────────────────────────
ROLES = {
    'superadmin':    'Super Administrator',
    'admin':         'Department Administrator',
    'staff':         'Administrative Staff',
    'dispatch':      'Dispatch Officer',
    'records':       'Records Officer',
    'finance':       'Finance Officer',
    'procurement':   'Procurement Officer',
}

def now_utc():
    return datetime.now(timezone.utc)


# ── Department ─────────────────────────────────────────────────────────────────
class Department(db.Model):
    __tablename__ = 'departments'
    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(200), nullable=False, unique=True)
    code        = db.Column(db.String(20),  nullable=False, unique=True)
    description = db.Column(db.Text)
    head_name   = db.Column(db.String(200))
    is_active   = db.Column(db.Boolean, default=True)
    created_at  = db.Column(db.DateTime(timezone=True), default=now_utc)

    members     = db.relationship('User', foreign_keys='User.dept_id',
                                  backref='dept', lazy='dynamic')

# ── User ────────────────────────────────────────────────────────────────────
class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id           = db.Column(db.Integer, primary_key=True)
    username     = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email        = db.Column(db.String(120), unique=True, nullable=False)
    full_name    = db.Column(db.String(120), nullable=False)
    department   = db.Column(db.String(100))
    role         = db.Column(db.String(20), nullable=False, default='staff')
    password_hash= db.Column(db.LargeBinary, nullable=False)
    dept_id      = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    is_superadmin= db.Column(db.Boolean, default=False)
    is_active    = db.Column(db.Boolean, default=True)
    created_at   = db.Column(db.DateTime(timezone=True), default=now_utc)
    last_login   = db.Column(db.DateTime(timezone=True))

    def set_password(self, password):
        self.password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt())

    def check_password(self, password):
        return bcrypt.checkpw(password.encode(), self.password_hash)

    @property
    def role_label(self):
        return ROLES.get(self.role, self.role)

    def has_role(self, *roles):
        if self.is_superadmin: return True
        return self.role in roles or self.role == 'admin'

    def __repr__(self):
        return f'<User {self.username}>'

# ── Letter ──────────────────────────────────────────────────────────────────
class Letter(db.Model):
    __tablename__ = 'letters'
    id           = db.Column(db.Integer, primary_key=True)
    ref_number   = db.Column(db.String(30), unique=True, nullable=False, index=True)
    direction    = db.Column(db.String(10), nullable=False)  # incoming / outgoing
    sender       = db.Column(db.String(200))
    recipient    = db.Column(db.String(200))
    subject      = db.Column(db.String(300), nullable=False)
    department   = db.Column(db.String(100))
    body         = db.Column(db.Text)
    priority     = db.Column(db.String(10), default='normal')  # low/normal/high/urgent
    status       = db.Column(db.String(20), default='received')
    letter_date  = db.Column(db.Date)
    file_path    = db.Column(db.String(300))
    notes        = db.Column(db.Text)
    dept_id      = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by   = db.Column(db.Integer, db.ForeignKey('users.id'))
    assigned_to  = db.Column(db.Integer, db.ForeignKey('users.id'))
    handled_by_name = db.Column(db.String(200))
    created_at      = db.Column(db.DateTime(timezone=True), default=now_utc)
    updated_at      = db.Column(db.DateTime(timezone=True), default=now_utc, onupdate=now_utc)

    creator      = db.relationship('User', foreign_keys=[created_by], backref='letters_created')
    assignee     = db.relationship('User', foreign_keys=[assigned_to], backref='letters_assigned')

# ── Memo ────────────────────────────────────────────────────────────────────
class Memo(db.Model):
    __tablename__ = 'memos'
    id           = db.Column(db.Integer, primary_key=True)
    ref_number   = db.Column(db.String(30), unique=True, nullable=False)
    title        = db.Column(db.String(300), nullable=False)
    author_name  = db.Column(db.String(120))
    from_dept    = db.Column(db.String(100))
    to_dept      = db.Column(db.String(200))
    priority     = db.Column(db.String(10), default='normal')
    body         = db.Column(db.Text, nullable=False)
    file_path    = db.Column(db.String(300))
    status       = db.Column(db.String(20), default='draft')
    memo_date    = db.Column(db.Date)
    minuted_to_name = db.Column(db.String(200))
    feedback        = db.Column(db.Text)
    returned_at     = db.Column(db.DateTime(timezone=True))
    dept_id         = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by      = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at      = db.Column(db.DateTime(timezone=True), default=now_utc)
    updated_at      = db.Column(db.DateTime(timezone=True), default=now_utc, onupdate=now_utc)

    creator         = db.relationship('User', foreign_keys=[created_by], backref='memos_created')

# ── Dispatch ─────────────────────────────────────────────────────────────────
class Dispatch(db.Model):
    __tablename__ = 'dispatches'
    id              = db.Column(db.Integer, primary_key=True)
    ref_number      = db.Column(db.String(30), unique=True, nullable=False)
    letter_id       = db.Column(db.Integer, db.ForeignKey('letters.id'), nullable=True)
    description     = db.Column(db.String(300), nullable=False)
    recipient_name  = db.Column(db.String(200), nullable=False)
    recipient_dept  = db.Column(db.String(200))
    recipient_phone = db.Column(db.String(20))
    courier         = db.Column(db.String(100))
    dept_id         = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    dispatched_by   = db.Column(db.Integer, db.ForeignKey('users.id'))
    dispatched_at   = db.Column(db.DateTime(timezone=True), default=now_utc)
    delivered_at    = db.Column(db.DateTime(timezone=True))
    status          = db.Column(db.String(20), default='pending')  # pending/delivered/returned
    notes           = db.Column(db.Text)
    signature_path  = db.Column(db.String(300))
    created_at      = db.Column(db.DateTime(timezone=True), default=now_utc)

    dispatcher      = db.relationship('User', foreign_keys=[dispatched_by], backref='dispatches')
    letter          = db.relationship('Letter', backref='dispatches')

# ── MoMo Transaction ─────────────────────────────────────────────────────────
class MoMoTransaction(db.Model):
    __tablename__ = 'momo_transactions'
    id             = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.String(100), unique=True, nullable=False)
    sender_name    = db.Column(db.String(200), nullable=False)
    phone_number   = db.Column(db.String(20), nullable=False)
    amount         = db.Column(db.Numeric(12, 2), nullable=False)
    purpose        = db.Column(db.String(300), nullable=False)
    network        = db.Column(db.String(20))  # MTN/Vodafone/AirtelTigo
    transaction_date = db.Column(db.Date, nullable=False)
    proof_path     = db.Column(db.String(300))
    notes          = db.Column(db.Text)
    dept_id      = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by     = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at     = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator        = db.relationship('User', foreign_keys=[created_by], backref='momo_entries')

# ── Expense (CAPEX / OPEX) ───────────────────────────────────────────────────
class Expense(db.Model):
    __tablename__ = 'expenses'
    id             = db.Column(db.Integer, primary_key=True)
    ref_number     = db.Column(db.String(30), unique=True, nullable=False)
    expense_type   = db.Column(db.String(10), nullable=False)   # CAPEX / OPEX
    category       = db.Column(db.String(100), nullable=False)
    description    = db.Column(db.String(300), nullable=False)
    department     = db.Column(db.String(100))
    vendor         = db.Column(db.String(200))
    amount         = db.Column(db.Numeric(14, 2), nullable=False)
    expense_date   = db.Column(db.Date, nullable=False)
    approval_status= db.Column(db.String(20), default='pending')  # pending/approved/rejected
    approved_by    = db.Column(db.Integer, db.ForeignKey('users.id'))
    document_path  = db.Column(db.String(300))
    notes          = db.Column(db.Text)
    dept_id      = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by     = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at     = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator        = db.relationship('User', foreign_keys=[created_by], backref='expenses_created')
    approver       = db.relationship('User', foreign_keys=[approved_by], backref='expenses_approved')

# ── Purchase ─────────────────────────────────────────────────────────────────
class Purchase(db.Model):
    __tablename__ = 'purchases'
    id             = db.Column(db.Integer, primary_key=True)
    ref_number     = db.Column(db.String(30), unique=True, nullable=False)
    item_name      = db.Column(db.String(200), nullable=False)
    category       = db.Column(db.String(100))
    quantity       = db.Column(db.Integer, nullable=False)
    unit_price     = db.Column(db.Numeric(10, 2), nullable=False)
    total_price    = db.Column(db.Numeric(12, 2), nullable=False)
    supplier       = db.Column(db.String(200))
    purchase_date  = db.Column(db.Date, nullable=False)
    receipt_path   = db.Column(db.String(300))
    staff_responsible = db.Column(db.String(120))
    notes          = db.Column(db.Text)
    dept_id      = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by     = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at     = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator        = db.relationship('User', foreign_keys=[created_by], backref='purchases_created')

# ── Imprest ──────────────────────────────────────────────────────────────────
class Imprest(db.Model):
    __tablename__ = 'imprests'
    id                  = db.Column(db.Integer, primary_key=True)
    ref_number          = db.Column(db.String(30), unique=True, nullable=False)
    imprest_type        = db.Column(db.String(10), default='request')  # request / retire
    staff_name          = db.Column(db.String(120), nullable=False)
    staff_id            = db.Column(db.String(30))
    department          = db.Column(db.String(100))
    amount_issued       = db.Column(db.Numeric(12, 2), nullable=False)
    issue_date          = db.Column(db.Date, nullable=False)
    purpose             = db.Column(db.String(300))
    amount_spent        = db.Column(db.Numeric(12, 2), default=0)
    remaining_balance   = db.Column(db.Numeric(12, 2))
    status              = db.Column(db.String(20), default='active')  # active/retired/closed
    retirement_date     = db.Column(db.Date)
    receipt_path        = db.Column(db.String(300))
    cheque_received     = db.Column(db.Boolean, default=False)
    cheque_received_date= db.Column(db.Date)
    cheque_given        = db.Column(db.Boolean, default=False)
    cheque_given_date   = db.Column(db.Date)
    notes               = db.Column(db.Text)
    dept_id             = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by          = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at          = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator             = db.relationship('User', foreign_keys=[created_by], backref='imprests_created')

# ── Reimbursement ─────────────────────────────────────────────────────────────
class Reimbursement(db.Model):
    __tablename__ = 'reimbursements'
    id                   = db.Column(db.Integer, primary_key=True)
    ref_number           = db.Column(db.String(30), unique=True, nullable=False)
    staff_name           = db.Column(db.String(120), nullable=False)
    staff_id             = db.Column(db.String(30))
    department           = db.Column(db.String(100))
    item_description     = db.Column(db.String(300), nullable=False)
    amount               = db.Column(db.Numeric(12, 2), nullable=False)
    purchase_date        = db.Column(db.Date, nullable=False)
    receipt_path         = db.Column(db.String(300))
    status               = db.Column(db.String(20), default='pending')  # pending/approved/paid/rejected
    approved_by          = db.Column(db.Integer, db.ForeignKey('users.id'))
    approval_date        = db.Column(db.Date)
    cheque_received      = db.Column(db.Boolean, default=False)
    cheque_received_date = db.Column(db.Date)
    cheque_disbursed     = db.Column(db.Boolean, default=False)
    cheque_disbursed_date= db.Column(db.Date)
    notes                = db.Column(db.Text)
    dept_id              = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by           = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at           = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator              = db.relationship('User', foreign_keys=[created_by], backref='reimbursements_created')
    approver             = db.relationship('User', foreign_keys=[approved_by], backref='reimbursements_approved')

# ── IGF Entry (Internally Generated Funds) ────────────────────────────────────
class IGFEntry(db.Model):
    __tablename__ = 'igf_entries'
    id           = db.Column(db.Integer, primary_key=True)
    ref_number   = db.Column(db.String(30), unique=True, nullable=False)
    source       = db.Column(db.String(200), nullable=False)
    description  = db.Column(db.String(300))
    amount       = db.Column(db.Numeric(14, 2), nullable=False)
    receipt_date = db.Column(db.Date, nullable=False)
    receipt_path = db.Column(db.String(300))
    notes        = db.Column(db.Text)
    status       = db.Column(db.String(20), default='received')
    dept_id      = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by   = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at   = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator      = db.relationship('User', foreign_keys=[created_by], backref='igf_entries_created')

# ── IGF Expenditure ───────────────────────────────────────────────────────────
class IGFExpenditure(db.Model):
    __tablename__ = 'igf_expenditures'
    id            = db.Column(db.Integer, primary_key=True)
    ref_number    = db.Column(db.String(30), unique=True, nullable=False)
    payee         = db.Column(db.String(200), nullable=False)
    purpose       = db.Column(db.String(300), nullable=False)
    amount        = db.Column(db.Numeric(14, 2), nullable=False)
    payment_date  = db.Column(db.Date, nullable=False)
    payment_mode  = db.Column(db.String(50), default='cheque')   # cheque / transfer / cash
    voucher_path  = db.Column(db.String(300))
    notes         = db.Column(db.Text)
    status        = db.Column(db.String(20), default='paid')
    dept_id       = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by    = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at    = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator       = db.relationship('User', foreign_keys=[created_by], backref='igf_expenditures_created')
    dept          = db.relationship('Department', foreign_keys=[dept_id])

# ── Activity Log ──────────────────────────────────────────────────────────────
class ActivityLog(db.Model):
    __tablename__ = 'activity_logs'
    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id'))
    action     = db.Column(db.String(50), nullable=False)
    module     = db.Column(db.String(50))
    record_id  = db.Column(db.Integer)
    details    = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime(timezone=True), default=now_utc)

    user       = db.relationship('User', backref='activity_logs')

# ── Shared Document Link ──────────────────────────────────────────────────────
class SharedLink(db.Model):
    __tablename__ = 'shared_links'
    id          = db.Column(db.Integer, primary_key=True)
    token       = db.Column(db.String(64), unique=True, nullable=False, index=True)
    file_path   = db.Column(db.String(300), nullable=False)
    filename    = db.Column(db.String(200))
    module      = db.Column(db.String(50))          # letters, memos, etc.
    record_id   = db.Column(db.Integer)
    permission  = db.Column(db.String(10), default='view')  # view / download
    created_by  = db.Column(db.Integer, db.ForeignKey('users.id'))
    note        = db.Column(db.String(300))
    expires_at  = db.Column(db.DateTime(timezone=True))
    max_uses    = db.Column(db.Integer, default=0)   # 0 = unlimited
    use_count   = db.Column(db.Integer, default=0)
    is_active   = db.Column(db.Boolean, default=True)
    created_at  = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator     = db.relationship('User', foreign_keys=[created_by], backref='shared_links')


# ── Requisition ───────────────────────────────────────────────────────────────
class Requisition(db.Model):
    __tablename__ = 'requisitions'
    id              = db.Column(db.Integer, primary_key=True)
    ref_number      = db.Column(db.String(30), unique=True, nullable=False)
    form_type       = db.Column(db.String(10), nullable=False)   # online / manual
    its_code        = db.Column(db.String(50))
    title           = db.Column(db.String(300), nullable=False)
    requested_by    = db.Column(db.String(120), nullable=False)
    department      = db.Column(db.String(100))
    items_json      = db.Column(db.Text)           # JSON list for online form
    total_amount    = db.Column(db.Numeric(14, 2), default=0)
    purpose         = db.Column(db.String(500))
    priority        = db.Column(db.String(10), default='normal')  # low/normal/high/urgent
    req_date        = db.Column(db.Date, nullable=False)
    status          = db.Column(db.String(20), default='pending')  # pending/approved/rejected/fulfilled
    approved_by     = db.Column(db.Integer, db.ForeignKey('users.id'))
    approval_date   = db.Column(db.Date)
    file_path       = db.Column(db.String(300))    # manual upload
    notes           = db.Column(db.Text)
    dept_id         = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by      = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at      = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator         = db.relationship('User', foreign_keys=[created_by], backref='requisitions_created')
    approver        = db.relationship('User', foreign_keys=[approved_by], backref='requisitions_approved')


# ── Petty Cash ────────────────────────────────────────────────────────────────
class PettyCash(db.Model):
    __tablename__ = 'petty_cash'
    id               = db.Column(db.Integer, primary_key=True)
    ref_number       = db.Column(db.String(30), unique=True, nullable=False)
    description      = db.Column(db.String(300), nullable=False)
    paid_to          = db.Column(db.String(120), nullable=False)
    department       = db.Column(db.String(100))
    category         = db.Column(db.String(100))   # Stationery/Transport/Refreshments/Maintenance/Other
    amount           = db.Column(db.Numeric(12, 2), nullable=False)
    transaction_date = db.Column(db.Date, nullable=False)
    receipt_path     = db.Column(db.String(300))
    status           = db.Column(db.String(20), default='pending')  # pending/approved/paid/rejected
    approved_by      = db.Column(db.Integer, db.ForeignKey('users.id'))
    approval_date    = db.Column(db.Date)
    notes            = db.Column(db.Text)
    dept_id          = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    created_by       = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at       = db.Column(db.DateTime(timezone=True), default=now_utc)

    creator          = db.relationship('User', foreign_keys=[created_by], backref='pettycash_created')
    approver         = db.relationship('User', foreign_keys=[approved_by], backref='pettycash_approved')

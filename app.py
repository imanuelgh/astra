import os, re, io, csv
from datetime import datetime, date, timezone
import io, csv, tarfile, shutil
from functools import wraps

from flask import (Flask, render_template, redirect, url_for, request,
                   flash, session, send_file, jsonify, abort, g)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)
from flask_migrate import Migrate
from werkzeug.utils import secure_filename
from sqlalchemy import func, extract
import openpyxl
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

from config import Config
from models import (db, User, Letter, Memo, Dispatch, MoMoTransaction,
                    Expense, Purchase, Imprest, Reimbursement, ActivityLog,
                    SharedLink, Department, Requisition, PettyCash, IGFEntry,
                    IGFExpenditure, ROLES)

# ── App factory ───────────────────────────────────────────────────────────────
def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)
    Migrate(app, db)

    login_mgr = LoginManager(app)
    login_mgr.login_view = 'login'
    login_mgr.login_message_category = 'warning'

    @login_mgr.user_loader
    def load_user(uid):
        return db.session.get(User, int(uid))

    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    for sub in ('letters','memos','dispatch','momo','expenses','purchases','imprests','reimbursements','requisitions','petty_cash','igf','igf_expenditure'):
        os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], sub), exist_ok=True)

    return app

app = create_app()

# ── Helpers ───────────────────────────────────────────────────────────────────
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def save_file(file, subfolder):
    if file and allowed_file(file.filename):
        fn = secure_filename(file.filename)
        ts = datetime.now().strftime('%Y%m%d%H%M%S_')
        fn = ts + fn
        path = os.path.join(app.config['UPLOAD_FOLDER'], subfolder, fn)
        file.save(path)
        return os.path.join(subfolder, fn)
    return None

def log_action(action, module=None, record_id=None, details=None):
    try:
        entry = ActivityLog(
            user_id=current_user.id if current_user.is_authenticated else None,
            action=action, module=module, record_id=record_id,
            details=details, ip_address=request.remote_addr)
        db.session.add(entry)
        db.session.commit()
    except Exception:
        pass

def gen_ref(prefix, model):
    yr = datetime.now().year
    count = db.session.query(model).count() + 1
    return f"{prefix}-{yr}-{count:04d}"

def _dq(model, base_q=None):
    """Apply department scope to query."""
    q = base_q if base_q is not None else model.query
    if current_user.is_authenticated and not current_user.is_superadmin and current_user.dept_id:
        q = q.filter(model.dept_id == current_user.dept_id)
    return q

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        @login_required
        def decorated(*args, **kwargs):
            if current_user.is_superadmin or current_user.role == 'admin' or current_user.role in roles:
                return f(*args, **kwargs)
            abort(403)
        return decorated
    return decorator

# ── Context processors ────────────────────────────────────────────────────────
@app.context_processor
def inject_globals():
    counts = {}
    if current_user.is_authenticated:
        counts = {
            'letters_pending':  _dq(Letter, Letter.query.filter(
                                    Letter.status.in_(['received','assigned','in_review']))).count(),
            'dispatch_pending': _dq(Dispatch, Dispatch.query.filter_by(status='pending')).count(),
            'reimb_pending':    _dq(Reimbursement, Reimbursement.query.filter_by(status='pending')).count(),
            'expense_pending':  _dq(Expense, Expense.query.filter_by(approval_status='pending')).count(),
        }
    return dict(counts=counts, current_dept=current_user.dept if current_user.is_authenticated else None)

# ═══════════════════════════════════════════════════════════════════════════════
# AUTH
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/login', methods=['GET','POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form.get('username','').strip().lower()
        password = request.form.get('password','')
        user = User.query.filter_by(username=username, is_active=True).first()
        if user and user.check_password(password):
            login_user(user, remember=False)
            user.last_login = datetime.now(timezone.utc)
            db.session.commit()
            log_action('login', 'auth')
            return redirect(request.args.get('next') or url_for('dashboard'))
        flash('Invalid username or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    log_action('logout', 'auth')
    logout_user()
    return redirect(url_for('login'))

# ═══════════════════════════════════════════════════════════════════════════════
# DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/')
@login_required
def dashboard():
    today = date.today()
    yr = today.year
    mo = today.month

    if current_user.is_superadmin and Department.query.count() == 0:
        return redirect(url_for('dept_new'))

    stats = {
        'letters_total':   _dq(Letter).count(),
        'letters_incoming':_dq(Letter).filter_by(direction='incoming').count(),
        'letters_outgoing':_dq(Letter).filter_by(direction='outgoing').count(),
        'letters_pending': _dq(Letter,Letter.query.filter(Letter.status.in_(['received','assigned','in_review']))).count(),
        'memos_total':     _dq(Memo).count(),
        'dispatch_pending':_dq(Dispatch,Dispatch.query.filter_by(status='pending')).count(),
        'dispatch_total':  _dq(Dispatch).count(),
        'momo_month':      _dq(MoMoTransaction,db.session.query(func.sum(MoMoTransaction.amount)).filter(
                               extract('year',MoMoTransaction.transaction_date)==yr,
                               extract('month',MoMoTransaction.transaction_date)==mo)).scalar() or 0,
        'capex_total':     _dq(Expense,db.session.query(func.sum(Expense.amount)).filter_by(expense_type='CAPEX')).scalar() or 0,
        'opex_total':      _dq(Expense,db.session.query(func.sum(Expense.amount)).filter_by(expense_type='OPEX')).scalar() or 0,
        'purchases_month': _dq(Purchase,db.session.query(func.sum(Purchase.total_price)).filter(
                               extract('year',Purchase.purchase_date)==yr,
                               extract('month',Purchase.purchase_date)==mo)).scalar() or 0,
        'imprest_active':  _dq(Imprest,Imprest.query.filter_by(status='active')).count(),
        'reimb_pending':   _dq(Reimbursement,Reimbursement.query.filter_by(status='pending')).count(),
        'requisitions_pending': _dq(Requisition, Requisition.query.filter_by(status='pending')).count(),
        'requisitions_total':   _dq(Requisition).count(),
        'pettycash_pending':    _dq(PettyCash,   PettyCash.query.filter_by(status='pending')).count(),
        'pettycash_month':      _dq(PettyCash,   db.session.query(func.sum(PettyCash.amount)).filter_by(status='paid').filter(
                               extract('year',PettyCash.transaction_date)==yr,
                               extract('month',PettyCash.transaction_date)==mo)).scalar() or 0,

    }

    # Monthly letter chart (last 6 months)
    chart_labels, chart_in, chart_out = [], [], []
    for i in range(5, -1, -1):
        m = today.month - i
        y = today.year
        while m < 1: m += 12; y -= 1
        chart_labels.append(date(y, m, 1).strftime('%b %Y'))
        chart_in.append(Letter.query.filter(
            Letter.direction=='incoming',
            extract('year',Letter.created_at)==y,
            extract('month',Letter.created_at)==m).count())
        chart_out.append(Letter.query.filter(
            Letter.direction=='outgoing',
            extract('year',Letter.created_at)==y,
            extract('month',Letter.created_at)==m).count())

    recent_letters  = _dq(Letter).order_by(Letter.created_at.desc()).limit(8).all()
    recent_dispatch = _dq(Dispatch).order_by(Dispatch.created_at.desc()).limit(6).all()
    recent_momo     = _dq(MoMoTransaction).order_by(MoMoTransaction.created_at.desc()).limit(6).all()
    recent_requisitions = _dq(Requisition).order_by(Requisition.created_at.desc()).limit(6).all()
    recent_pettycash    = _dq(PettyCash).order_by(PettyCash.created_at.desc()).limit(6).all()

    return render_template('dashboard.html',
        stats=stats, chart_labels=chart_labels,
        chart_in=chart_in, chart_out=chart_out,
        recent_letters=recent_letters,
        recent_dispatch=recent_dispatch,
        recent_momo=recent_momo,
        recent_requisitions=recent_requisitions,
        recent_pettycash=recent_pettycash)

# ═══════════════════════════════════════════════════════════════════════════════
# LETTERS
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/letters')
@login_required
def letters():
    q = _dq(Letter)
    direction = request.args.get('direction')
    status    = request.args.get('status')
    search    = request.args.get('q','').strip()
    if direction: q = q.filter_by(direction=direction)
    if status:    q = q.filter_by(status=status)
    if search:    q = q.filter(Letter.subject.ilike(f'%{search}%') | Letter.sender.ilike(f'%{search}%') |
                                Letter.ref_number.ilike(f'%{search}%'))
    items = q.order_by(Letter.created_at.desc()).all()
    users = User.query.filter_by(is_active=True).all()
    return render_template('letters/index.html', items=items, users=users,
                           direction=direction, status=status, search=search)

@app.route('/letters/create', methods=['GET','POST'])
@login_required
def letters_create():
    if request.method == 'POST':
        letter = Letter(
            ref_number  = gen_ref('LTR', Letter),
            direction   = request.form['direction'],
            sender      = request.form.get('sender',''),
            recipient   = request.form.get('recipient',''),
            subject     = request.form['subject'],
            department  = request.form.get('department',''),
            body        = request.form.get('body',''),
            priority    = request.form.get('priority','normal'),
            status      = 'received',
            letter_date = datetime.strptime(request.form['letter_date'],'%Y-%m-%d').date() if request.form.get('letter_date') else date.today(),
            notes       = request.form.get('notes',''),
            dept_id     = current_user.dept_id,
            created_by  = current_user.id,
        )
        if 'file' in request.files:
            letter.file_path = save_file(request.files['file'], 'letters')
        db.session.add(letter)
        db.session.commit()
        log_action('create', 'letters', letter.id, f'Ref: {letter.ref_number}')
        flash(f'Letter {letter.ref_number} registered.', 'success')
        return redirect(url_for('letters'))
    return render_template('letters/create.html')

@app.route('/letters/<int:lid>')
@login_required
def letter_detail(lid):
    letter = Letter.query.get_or_404(lid)
    users  = User.query.filter_by(is_active=True).all()
    return render_template('letters/detail.html', letter=letter, users=users)

@app.route('/letters/<int:lid>/update', methods=['POST'])
@login_required
def letter_update(lid):
    letter = Letter.query.get_or_404(lid)
    letter.status          = request.form.get('status', letter.status)
    assigned = request.form.get('assigned_to')
    letter.assigned_to     = int(assigned) if assigned else None
    letter.handled_by_name = request.form.get('handled_by_name', letter.handled_by_name)
    letter.notes           = request.form.get('notes', letter.notes)
    db.session.commit()
    log_action('update', 'letters', lid)
    flash('Letter updated.', 'success')
    return redirect(url_for('letter_detail', lid=lid))

# ═══════════════════════════════════════════════════════════════════════════════
# MEMOS
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/memos')
@login_required
def memos():
    q = _dq(Memo)
    status = request.args.get('status')
    search = request.args.get('q','').strip()
    if status: q = q.filter_by(status=status)
    if search: q = q.filter(Memo.title.ilike(f'%{search}%') | Memo.ref_number.ilike(f'%{search}%'))
    items = q.order_by(Memo.created_at.desc()).all()
    return render_template('memos/index.html', items=items, status=status, search=search)

@app.route('/memos/create', methods=['GET','POST'])
@login_required
def memos_create():
    users = User.query.filter_by(is_active=True).order_by(User.full_name).all()
    if request.method == 'POST':
        action = request.form.get('action','draft')
        memo = Memo(
            ref_number      = gen_ref('MEMO', Memo),
            title           = request.form['title'],
            author_name     = request.form.get('author_name', current_user.full_name),
            from_dept       = request.form.get('from_dept', current_user.department or ''),
            to_dept         = request.form.get('to_dept',''),
            priority        = request.form.get('priority','normal'),
            body            = request.form['body'],
            memo_date       = datetime.strptime(request.form['memo_date'],'%Y-%m-%d').date() if request.form.get('memo_date') else date.today(),
            status          = 'issued' if action == 'issue' else 'draft',
            minuted_to_name = request.form.get('minuted_to_name',''),
            dept_id         = current_user.dept_id,
            created_by      = current_user.id,
        )
        if 'file' in request.files:
            memo.file_path = save_file(request.files['file'], 'memos')
        db.session.add(memo)
        db.session.commit()
        log_action('create', 'memos', memo.id)
        flash(f'Memo {memo.ref_number} saved.', 'success')
        return redirect(url_for('memos'))
    return render_template('memos/create.html', users=users)

@app.route('/memos/<int:mid>')
@login_required
def memo_detail(mid):
    memo = Memo.query.get_or_404(mid)
    users = User.query.filter_by(is_active=True).order_by(User.full_name).all()
    return render_template('memos/detail.html', memo=memo, users=users)

@app.route('/memos/<int:mid>/edit', methods=['GET','POST'])
@login_required
def memo_edit(mid):
    memo = Memo.query.get_or_404(mid)
    users = User.query.filter_by(is_active=True).order_by(User.full_name).all()
    if request.method == 'POST':
        memo.title           = request.form['title']
        memo.author_name     = request.form.get('author_name', memo.author_name)
        memo.from_dept       = request.form.get('from_dept', memo.from_dept)
        memo.to_dept         = request.form.get('to_dept', memo.to_dept)
        memo.priority        = request.form.get('priority', memo.priority)
        memo.body            = request.form['body']
        memo.memo_date       = datetime.strptime(request.form['memo_date'],'%Y-%m-%d').date() if request.form.get('memo_date') else memo.memo_date
        memo.minuted_to_name = request.form.get('minuted_to_name', memo.minuted_to_name)
        if 'file' in request.files and request.files['file'].filename:
            memo.file_path = save_file(request.files['file'], 'memos')
        db.session.commit()
        log_action('update', 'memos', memo.id)
        flash('Memo updated.', 'success')
        return redirect(url_for('memo_detail', mid=mid))
    return render_template('memos/edit.html', memo=memo, users=users)

@app.route('/memos/<int:mid>/feedback', methods=['POST'])
@login_required
def memo_feedback(mid):
    memo = Memo.query.get_or_404(mid)
    memo.feedback = request.form.get('feedback', '')
    if request.form.get('mark_returned'):
        memo.returned_at = datetime.now(timezone.utc)
        memo.status = 'returned'
    db.session.commit()
    flash('Feedback recorded.', 'success')
    return redirect(url_for('memo_detail', mid=mid))

@app.route('/memos/<int:mid>/close', methods=['POST'])
@login_required
def memo_close(mid):
    memo = Memo.query.get_or_404(mid)
    memo.status = 'archived'
    db.session.commit()
    flash(f'Memo {memo.ref_number} cycle closed and archived.', 'success')
    return redirect(url_for('memos'))

# ═══════════════════════════════════════════════════════════════════════════════
# DISPATCH
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/dispatch')
@login_required
def dispatch():
    q = _dq(Dispatch)
    status = request.args.get('status')
    search = request.args.get('q','').strip()
    if status: q = q.filter_by(status=status)
    if search: q = q.filter(Dispatch.ref_number.ilike(f'%{search}%') | Dispatch.recipient_name.ilike(f'%{search}%'))
    items = q.order_by(Dispatch.created_at.desc()).all()
    return render_template('dispatch/index.html', items=items, status=status, search=search)

@app.route('/dispatch/create', methods=['GET','POST'])
@login_required
def dispatch_create():
    if request.method == 'POST':
        d = Dispatch(
            ref_number      = gen_ref('DSP', Dispatch),
            letter_id       = request.form.get('letter_id') or None,
            description     = request.form['description'],
            recipient_name  = request.form['recipient_name'],
            recipient_dept  = request.form.get('recipient_dept',''),
            recipient_phone = request.form.get('recipient_phone',''),
            courier         = request.form.get('courier',''),
            dept_id         = current_user.dept_id,
            dispatched_by   = current_user.id,
            status          = 'pending',
            notes           = request.form.get('notes',''),
        )
        db.session.add(d)
        db.session.commit()
        log_action('create', 'dispatch', d.id)
        flash(f'Dispatch {d.ref_number} created.', 'success')
        return redirect(url_for('dispatch'))
    letters_list = Letter.query.order_by(Letter.created_at.desc()).all()
    return render_template('dispatch/create.html', letters=letters_list)

@app.route('/dispatch/<int:did>/status', methods=['POST'])
@login_required
def dispatch_update(did):
    d = Dispatch.query.get_or_404(did)
    d.status = request.form['status']
    if d.status == 'delivered':
        d.delivered_at = datetime.now(timezone.utc)
    db.session.commit()
    flash('Status updated.', 'success')
    return redirect(url_for('dispatch'))

# ═══════════════════════════════════════════════════════════════════════════════
# MOBILE MONEY
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/momo')
@login_required
def momo():
    q = _dq(MoMoTransaction)
    search = request.args.get('q','').strip()
    if search: q = q.filter(MoMoTransaction.sender_name.ilike(f'%{search}%') |
                             MoMoTransaction.transaction_id.ilike(f'%{search}%'))
    items = q.order_by(MoMoTransaction.created_at.desc()).all()
    total = _dq(MoMoTransaction,db.session.query(func.sum(MoMoTransaction.amount))).scalar() or 0
    return render_template('momo/index.html', items=items, total=total, search=search)

@app.route('/momo/create', methods=['GET','POST'])
@login_required
def momo_create():
    if request.method == 'POST':
        t = MoMoTransaction(
            transaction_id   = request.form['transaction_id'],
            sender_name      = request.form['sender_name'],
            phone_number     = request.form['phone_number'],
            amount           = float(request.form['amount']),
            purpose          = request.form['purpose'],
            network          = request.form.get('network',''),
            transaction_date = datetime.strptime(request.form['transaction_date'],'%Y-%m-%d').date(),
            notes            = request.form.get('notes',''),
            dept_id          = current_user.dept_id,
            created_by       = current_user.id,
        )
        if 'proof' in request.files:
            t.proof_path = save_file(request.files['proof'], 'momo')
        db.session.add(t)
        db.session.commit()
        log_action('create', 'momo', t.id)
        flash('MoMo transaction recorded.', 'success')
        return redirect(url_for('momo'))
    return render_template('momo/create.html')

# ═══════════════════════════════════════════════════════════════════════════════
# FINANCE (CAPEX / OPEX)
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/finance')
@login_required
def finance():
    q = _dq(Expense)
    etype  = request.args.get('type')
    status = request.args.get('status')
    search = request.args.get('q','').strip()
    if etype:  q = q.filter_by(expense_type=etype)
    if status: q = q.filter_by(approval_status=status)
    if search: q = q.filter(Expense.description.ilike(f'%{search}%') | Expense.category.ilike(f'%{search}%'))
    items = q.order_by(Expense.created_at.desc()).all()
    capex_total = _dq(Expense,db.session.query(func.sum(Expense.amount)).filter_by(expense_type='CAPEX',approval_status='approved')).scalar() or 0
    opex_total  = _dq(Expense,db.session.query(func.sum(Expense.amount)).filter_by(expense_type='OPEX', approval_status='approved')).scalar() or 0
    return render_template('finance/index.html', items=items, capex_total=capex_total,
                           opex_total=opex_total, etype=etype, status=status, search=search)

@app.route('/finance/create', methods=['GET','POST'])
@login_required
def finance_create():
    if request.method == 'POST':
        e = Expense(
            ref_number    = gen_ref('EXP', Expense),
            expense_type  = request.form['expense_type'],
            category      = request.form['category'],
            description   = request.form['description'],
            department    = request.form.get('department',''),
            vendor        = request.form.get('vendor',''),
            amount        = float(request.form['amount']),
            expense_date  = datetime.strptime(request.form['expense_date'],'%Y-%m-%d').date(),
            notes         = request.form.get('notes',''),
            dept_id       = current_user.dept_id,
            created_by    = current_user.id,
        )
        if 'document' in request.files:
            e.document_path = save_file(request.files['document'], 'expenses')
        db.session.add(e)
        db.session.commit()
        log_action('create', 'finance', e.id)
        flash(f'Expense {e.ref_number} recorded.', 'success')
        return redirect(url_for('finance'))
    return render_template('finance/create.html')

@app.route('/finance/<int:eid>/approve', methods=['POST'])
@role_required('finance','admin')
def finance_approve(eid):
    e = Expense.query.get_or_404(eid)
    e.approval_status = request.form['status']
    e.approved_by = current_user.id
    db.session.commit()
    flash('Expense status updated.', 'success')
    return redirect(url_for('finance'))

# ═══════════════════════════════════════════════════════════════════════════════
# PURCHASES
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/purchases')
@login_required
def purchases():
    q = _dq(Purchase)
    search = request.args.get('q','').strip()
    category = request.args.get('category')
    if search: q = q.filter(Purchase.item_name.ilike(f'%{search}%'))
    if category: q = q.filter_by(category=category)
    items = q.order_by(Purchase.created_at.desc()).all()
    total = _dq(Purchase,db.session.query(func.sum(Purchase.total_price))).scalar() or 0
    return render_template('purchases/index.html', items=items, total=total, search=search, category=category)

@app.route('/purchases/create', methods=['GET','POST'])
@login_required
def purchases_create():
    if request.method == 'POST':
        qty   = int(request.form['quantity'])
        price = float(request.form['unit_price'])
        p = Purchase(
            ref_number        = gen_ref('PUR', Purchase),
            item_name         = request.form['item_name'],
            category          = request.form.get('category',''),
            quantity          = qty,
            unit_price        = price,
            total_price       = qty * price,
            supplier          = request.form.get('supplier',''),
            purchase_date     = datetime.strptime(request.form['purchase_date'],'%Y-%m-%d').date(),
            staff_responsible = request.form.get('staff_responsible', current_user.full_name),
            notes             = request.form.get('notes',''),
            dept_id           = current_user.dept_id,
            created_by        = current_user.id,
        )
        if 'receipt' in request.files:
            p.receipt_path = save_file(request.files['receipt'], 'purchases')
        db.session.add(p)
        db.session.commit()
        log_action('create', 'purchases', p.id)
        flash(f'Purchase {p.ref_number} recorded.', 'success')
        return redirect(url_for('purchases'))
    return render_template('purchases/create.html')

# ═══════════════════════════════════════════════════════════════════════════════
# IMPREST / PETTY CASH
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/imprest')
@login_required
def imprest():
    q = _dq(Imprest)
    status = request.args.get('status')
    if status: q = q.filter_by(status=status)
    items = q.order_by(Imprest.created_at.desc()).all()
    active_balance = _dq(Imprest,db.session.query(func.sum(Imprest.remaining_balance)).filter_by(status='active')).scalar() or 0
    return render_template('imprest/index.html', items=items, active_balance=active_balance, status=status)

@app.route('/imprest/create', methods=['GET','POST'])
@login_required
def imprest_create():
    if request.method == 'POST':
        issued = float(request.form['amount_issued'])
        spent  = float(request.form.get('amount_spent','0') or 0)
        i = Imprest(
            ref_number    = gen_ref('IMP', Imprest),
            imprest_type  = request.form.get('imprest_type', 'request'),
            staff_name    = request.form['staff_name'],
            staff_id      = request.form.get('staff_id',''),
            department    = request.form.get('department',''),
            amount_issued = issued,
            issue_date    = datetime.strptime(request.form['issue_date'],'%Y-%m-%d').date(),
            purpose       = request.form.get('purpose',''),
            amount_spent  = spent,
            remaining_balance = issued - spent,
            status        = 'active',
            notes         = request.form.get('notes',''),
            dept_id       = current_user.dept_id,
            created_by    = current_user.id,
        )
        if 'receipt' in request.files:
            i.receipt_path = save_file(request.files['receipt'], 'imprests')
        db.session.add(i)
        db.session.commit()
        log_action('create', 'imprest', i.id)
        flash(f'Imprest {i.ref_number} issued.', 'success')
        return redirect(url_for('imprest'))
    return render_template('imprest/create.html')

@app.route('/imprest/<int:iid>/retire', methods=['POST'])
@login_required
def imprest_retire(iid):
    i = Imprest.query.get_or_404(iid)
    spent = float(request.form.get('amount_spent', i.amount_spent))
    i.amount_spent = spent
    i.remaining_balance = float(i.amount_issued) - spent
    i.status = 'retired'
    i.retirement_date = date.today()
    i.notes = request.form.get('notes', i.notes)
    db.session.commit()
    flash('Imprest retired.', 'success')
    return redirect(url_for('imprest'))

@app.route('/imprest/<int:iid>/cheque', methods=['POST'])
@role_required('finance','admin')
def imprest_cheque(iid):
    i = Imprest.query.get_or_404(iid)
    action = request.form.get('action')
    if action == 'cheque_received':
        i.cheque_received = True
        i.cheque_received_date = date.today()
    elif action == 'cheque_given':
        i.cheque_given = True
        i.cheque_given_date = date.today()
    db.session.commit()
    flash('Cheque status updated.', 'success')
    return redirect(url_for('imprest'))

# ═══════════════════════════════════════════════════════════════════════════════
# REIMBURSEMENTS
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/reimbursements')
@login_required
def reimbursements():
    q = _dq(Reimbursement)
    status = request.args.get('status')
    if status: q = q.filter_by(status=status)
    items = q.order_by(Reimbursement.created_at.desc()).all()
    total_pending = _dq(Reimbursement,db.session.query(func.sum(Reimbursement.amount)).filter_by(status='pending')).scalar() or 0
    return render_template('reimbursements/index.html', items=items, total_pending=total_pending, status=status)

@app.route('/reimbursements/create', methods=['GET','POST'])
@login_required
def reimbursements_create():
    if request.method == 'POST':
        r = Reimbursement(
            ref_number       = gen_ref('RMB', Reimbursement),
            staff_name       = request.form['staff_name'],
            staff_id         = request.form.get('staff_id',''),
            department       = request.form.get('department',''),
            item_description = request.form['item_description'],
            amount           = float(request.form['amount']),
            purchase_date    = datetime.strptime(request.form['purchase_date'],'%Y-%m-%d').date(),
            notes            = request.form.get('notes',''),
            dept_id          = current_user.dept_id,
            created_by       = current_user.id,
        )
        if 'receipt' in request.files:
            r.receipt_path = save_file(request.files['receipt'], 'reimbursements')
        db.session.add(r)
        db.session.commit()
        log_action('create', 'reimbursements', r.id)
        flash(f'Reimbursement {r.ref_number} submitted.', 'success')
        return redirect(url_for('reimbursements'))
    return render_template('reimbursements/create.html')

@app.route('/reimbursements/<int:rid>/approve', methods=['POST'])
@role_required('finance','admin')
def reimbursements_approve(rid):
    r = Reimbursement.query.get_or_404(rid)
    new_status = request.form.get('status')
    if new_status:
        r.status = new_status
        r.approved_by = current_user.id
        r.approval_date = date.today()
    action = request.form.get('action')
    if action == 'cheque_received':
        r.cheque_received = True
        r.cheque_received_date = date.today()
    elif action == 'cheque_disbursed':
        r.cheque_disbursed = True
        r.cheque_disbursed_date = date.today()
    db.session.commit()
    flash('Reimbursement updated.', 'success')
    return redirect(url_for('reimbursements'))


# ═══════════════════════════════════════════════════════════════════════════════
# IGF (Internally Generated Funds)
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/igf')
@login_required
def igf():
    q = _dq(IGFEntry)
    search = request.args.get('q','').strip()
    if search: q = q.filter(IGFEntry.source.ilike(f'%{search}%') | IGFEntry.description.ilike(f'%{search}%'))
    items = q.order_by(IGFEntry.created_at.desc()).all()
    total_income = _dq(IGFEntry, db.session.query(func.sum(IGFEntry.amount))).scalar() or 0
    total_exp    = _dq(IGFExpenditure, db.session.query(func.sum(IGFExpenditure.amount))).scalar() or 0
    return render_template('igf/index.html', items=items, total=total_income,
                           total_exp=total_exp, balance=total_income - total_exp, search=search)

@app.route('/igf/create', methods=['GET','POST'])
@login_required
def igf_create():
    if request.method == 'POST':
        entry = IGFEntry(
            ref_number   = gen_ref('IGF', IGFEntry),
            source       = request.form['source'],
            description  = request.form.get('description',''),
            amount       = float(request.form['amount']),
            receipt_date = datetime.strptime(request.form['receipt_date'],'%Y-%m-%d').date(),
            notes        = request.form.get('notes',''),
            status       = 'received',
            dept_id      = current_user.dept_id,
            created_by   = current_user.id,
        )
        if 'receipt' in request.files:
            entry.receipt_path = save_file(request.files['receipt'], 'igf')
        db.session.add(entry)
        db.session.commit()
        log_action('create', 'igf', entry.id)
        flash(f'IGF entry {entry.ref_number} recorded.', 'success')
        return redirect(url_for('igf'))
    return render_template('igf/create.html')

# ── IGF Expenditure ────────────────────────────────────────────────────────────
@app.route('/igf/expenditure')
@login_required
def igf_expenditure():
    q = _dq(IGFExpenditure)
    search = request.args.get('q','').strip()
    if search: q = q.filter(IGFExpenditure.payee.ilike(f'%{search}%') | IGFExpenditure.purpose.ilike(f'%{search}%'))
    items = q.order_by(IGFExpenditure.created_at.desc()).all()
    total = _dq(IGFExpenditure, db.session.query(func.sum(IGFExpenditure.amount))).scalar() or 0
    return render_template('igf/expenditure_index.html', items=items, total=total, search=search)

@app.route('/igf/expenditure/create', methods=['GET','POST'])
@login_required
def igf_expenditure_create():
    if request.method == 'POST':
        entry = IGFExpenditure(
            ref_number   = gen_ref('IGFX', IGFExpenditure),
            payee        = request.form['payee'],
            purpose      = request.form['purpose'],
            amount       = float(request.form['amount']),
            payment_date = datetime.strptime(request.form['payment_date'],'%Y-%m-%d').date(),
            payment_mode = request.form.get('payment_mode','cheque'),
            notes        = request.form.get('notes',''),
            status       = 'paid',
            dept_id      = current_user.dept_id,
            created_by   = current_user.id,
        )
        if 'voucher' in request.files:
            entry.voucher_path = save_file(request.files['voucher'], 'igf_expenditure')
        db.session.add(entry)
        db.session.commit()
        log_action('create', 'igf_expenditure', entry.id)
        flash(f'IGF expenditure {entry.ref_number} recorded.', 'success')
        return redirect(url_for('igf_expenditure'))
    return render_template('igf/expenditure_create.html')


# ═══════════════════════════════════════════════════════════════════════════════
# REQUISITIONS
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/requisitions')
@login_required
def requisitions():
    import json as _json
    form_type = request.args.get('type')
    status    = request.args.get('status')
    q = _dq(Requisition)
    if form_type: q = q.filter_by(form_type=form_type)
    if status:    q = q.filter_by(status=status)
    items = q.order_by(Requisition.created_at.desc()).all()
    # parse items_json for display
    for item in items:
        try:
            item._items = _json.loads(item.items_json) if item.items_json else []
        except Exception:
            item._items = []
    return render_template('requisitions/index.html', items=items,
                           form_type=form_type, status=status)

@app.route('/requisitions/create', methods=['GET','POST'])
@login_required
def requisitions_create():
    import json as _json
    if request.method == 'POST':
        ftype  = request.form.get('form_type', 'online')
        title  = request.form.get('title', '').strip()
        req_by = request.form.get('requested_by', '').strip()
        dept   = request.form.get('department', '').strip()
        purpose= request.form.get('purpose', '').strip()
        priority = request.form.get('priority', 'normal')
        req_date = datetime.strptime(request.form['req_date'], '%Y-%m-%d').date()
        notes  = request.form.get('notes', '').strip()

        total  = 0.0
        items_json = None

        if ftype == 'online':
            names   = request.form.getlist('item_name[]')
            qtys    = request.form.getlist('item_qty[]')
            prices  = request.form.getlist('item_price[]')
            rows = []
            for n, q_val, p in zip(names, qtys, prices):
                if n.strip():
                    qty = float(q_val or 1)
                    price = float(p or 0)
                    rows.append({'name': n.strip(), 'qty': qty, 'unit_price': price,
                                 'subtotal': round(qty * price, 2)})
                    total += qty * price
            items_json = _json.dumps(rows)
        else:
            total = float(request.form.get('total_amount', 0) or 0)

        r = Requisition(
            ref_number   = gen_ref('REQ', Requisition),
            its_code     = request.form.get('its_code', '').strip(),
            form_type    = ftype,
            title        = title,
            requested_by = req_by,
            department   = dept,
            items_json   = items_json,
            total_amount = round(total, 2),
            purpose      = purpose,
            priority     = priority,
            req_date     = req_date,
            status       = 'pending',
            notes        = notes,
            dept_id      = current_user.dept_id,
            created_by   = current_user.id,
        )
        if ftype == 'manual' and 'req_file' in request.files:
            r.file_path = save_file(request.files['req_file'], 'requisitions')

        db.session.add(r)
        db.session.commit()
        log_action('create', 'requisition', r.id)
        flash(f'Requisition {r.ref_number} submitted.', 'success')
        return redirect(url_for('requisitions'))

    form_type = request.args.get('type', 'online')
    return render_template('requisitions/create.html', form_type=form_type)

@app.route('/requisitions/<int:rid>/status', methods=['POST'])
@login_required
def requisition_status(rid):
    r = Requisition.query.get_or_404(rid)
    new_status = request.form.get('status')
    if new_status in ('approved', 'rejected', 'fulfilled'):
        r.status = new_status
        if new_status == 'approved':
            r.approved_by   = current_user.id
            r.approval_date = date.today()
        db.session.commit()
        flash(f'Requisition {r.ref_number} marked as {new_status}.', 'success')
    return redirect(url_for('requisitions'))


# ═══════════════════════════════════════════════════════════════════════════════
# PETTY CASH
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/petty-cash')
@login_required
def petty_cash():
    status = request.args.get('status')
    q = _dq(PettyCash)
    if status: q = q.filter_by(status=status)
    items = q.order_by(PettyCash.created_at.desc()).all()
    total_paid = _dq(PettyCash, db.session.query(func.sum(PettyCash.amount)).filter_by(status='paid')).scalar() or 0
    pending_count = _dq(PettyCash, PettyCash.query.filter_by(status='pending')).count()
    return render_template('petty_cash/index.html', items=items,
                           total_paid=total_paid, pending_count=pending_count, status=status)

@app.route('/petty-cash/create', methods=['GET','POST'])
@login_required
def petty_cash_create():
    if request.method == 'POST':
        pc = PettyCash(
            ref_number       = gen_ref('PC', PettyCash),
            description      = request.form['description'].strip(),
            paid_to          = request.form['paid_to'].strip(),
            department       = request.form.get('department', '').strip(),
            category         = request.form.get('category', ''),
            amount           = float(request.form['amount']),
            transaction_date = datetime.strptime(request.form['transaction_date'], '%Y-%m-%d').date(),
            status           = 'pending',
            notes            = request.form.get('notes', '').strip(),
            dept_id          = current_user.dept_id,
            created_by       = current_user.id,
        )
        if 'receipt' in request.files:
            pc.receipt_path = save_file(request.files['receipt'], 'petty_cash')
        db.session.add(pc)
        db.session.commit()
        log_action('create', 'petty_cash', pc.id)
        flash(f'Petty Cash entry {pc.ref_number} recorded.', 'success')
        return redirect(url_for('petty_cash'))
    return render_template('petty_cash/create.html')

@app.route('/petty-cash/<int:pcid>/status', methods=['POST'])
@login_required
def petty_cash_status(pcid):
    pc = PettyCash.query.get_or_404(pcid)
    new_status = request.form.get('status')
    if new_status in ('approved', 'paid', 'rejected'):
        pc.status = new_status
        if new_status in ('approved', 'paid'):
            pc.approved_by   = current_user.id
            pc.approval_date = date.today()
        db.session.commit()
        flash(f'Petty Cash {pc.ref_number} marked as {new_status}.', 'success')
    return redirect(url_for('petty_cash'))


# ═══════════════════════════════════════════════════════════════════════════════
# REPORTS
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/reports')
@login_required
def reports():
    return render_template('reports/index.html')

@app.route('/reports/export')
@login_required
def reports_export():
    module  = request.args.get('module','letters')
    fmt     = request.args.get('format','csv')
    date_from = request.args.get('from')
    date_to   = request.args.get('to')

    data, headers = _get_report_data(module, date_from, date_to)

    if fmt == 'csv':
        return _export_csv(data, headers, module)
    elif fmt == 'excel':
        return _export_excel(data, headers, module)
    elif fmt == 'pdf':
        return _export_pdf(data, headers, module)
    abort(400)

def _get_report_data(module, date_from=None, date_to=None):
    if module == 'letters':
        q = _dq(Letter).order_by(Letter.created_at.desc())
        headers = ['Ref', 'Direction', 'Sender', 'Recipient', 'Subject', 'Department', 'Priority', 'Status', 'Date']
        rows = [(l.ref_number, l.direction, l.sender, l.recipient, l.subject,
                 l.department, l.priority, l.status, str(l.letter_date or '')) for l in q.all()]
    elif module == 'memos':
        q = _dq(Memo).order_by(Memo.created_at.desc())
        headers = ['Ref', 'Title', 'From Dept', 'To Dept', 'Priority', 'Status', 'Date']
        rows = [(m.ref_number, m.title, m.from_dept, m.to_dept, m.priority, m.status, str(m.memo_date or '')) for m in q.all()]
    elif module == 'dispatch':
        q = _dq(Dispatch).order_by(Dispatch.created_at.desc())
        headers = ['Ref', 'Description', 'Recipient', 'Dept', 'Status', 'Dispatched', 'Delivered']
        rows = [(d.ref_number, d.description, d.recipient_name, d.recipient_dept,
                 d.status, str(d.dispatched_at.date() if d.dispatched_at else ''),
                 str(d.delivered_at.date() if d.delivered_at else '')) for d in q.all()]
    elif module == 'momo':
        q = _dq(MoMoTransaction).order_by(MoMoTransaction.created_at.desc())
        headers = ['Txn ID', 'Sender', 'Phone', 'Amount (GHS)', 'Purpose', 'Network', 'Date']
        rows = [(t.transaction_id, t.sender_name, t.phone_number, str(t.amount),
                 t.purpose, t.network, str(t.transaction_date)) for t in q.all()]
    elif module == 'finance':
        q = _dq(Expense).order_by(Expense.created_at.desc())
        headers = ['Ref', 'Type', 'Category', 'Description', 'Dept', 'Vendor', 'Amount (GHS)', 'Status', 'Date']
        rows = [(e.ref_number, e.expense_type, e.category, e.description, e.department,
                 e.vendor, str(e.amount), e.approval_status, str(e.expense_date)) for e in q.all()]
    elif module == 'purchases':
        q = _dq(Purchase).order_by(Purchase.created_at.desc())
        headers = ['Ref', 'Item', 'Category', 'Qty', 'Unit Price', 'Total (GHS)', 'Supplier', 'Date', 'Staff']
        rows = [(p.ref_number, p.item_name, p.category, str(p.quantity),
                 str(p.unit_price), str(p.total_price), p.supplier,
                 str(p.purchase_date), p.staff_responsible) for p in q.all()]
    elif module == 'imprest':
        q = _dq(Imprest).order_by(Imprest.created_at.desc())
        headers = ['Ref', 'Staff', 'Dept', 'Issued (GHS)', 'Spent (GHS)', 'Balance (GHS)', 'Status', 'Date']
        rows = [(i.ref_number, i.staff_name, i.department, str(i.amount_issued),
                 str(i.amount_spent), str(i.remaining_balance), i.status, str(i.issue_date)) for i in q.all()]
    elif module == 'reimbursements':
        q = _dq(Reimbursement).order_by(Reimbursement.created_at.desc())
        headers = ['Ref', 'Staff', 'Dept', 'Item', 'Amount (GHS)', 'Status', 'Date']
        rows = [(r.ref_number, r.staff_name, r.department, r.item_description,
                 str(r.amount), r.status, str(r.purchase_date)) for r in q.all()]
    else:
        headers, rows = [], []
    return rows, headers

def _export_csv(data, headers, name):
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(headers)
    w.writerows(data)
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()),
                     mimetype='text/csv', as_attachment=True,
                     download_name=f'{name}_{date.today()}.csv')

def _export_excel(data, headers, name):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = name.title()
    ws.append(headers)
    for row in data:
        ws.append(list(row))
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'{name}_{date.today()}.xlsx')

def _export_pdf(data, headers, name):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=20, leftMargin=20, topMargin=40, bottomMargin=30)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f'UG-ITD — {name.upper()} Report', styles['Heading1']),
        Paragraph(f'Generated: {datetime.now().strftime("%d %B %Y %H:%M")}', styles['Normal']),
        Spacer(1, 12),
    ]
    table_data = [headers] + [list(r) for r in data]
    t = Table(table_data, repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#003580')),
        ('TEXTCOLOR',  (0,0), (-1,0), colors.white),
        ('FONTSIZE',   (0,0), (-1,-1), 7),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f0f4ff')]),
        ('GRID', (0,0), (-1,-1), 0.4, colors.grey),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
    ]))
    elements.append(t)
    doc.build(elements)
    buf.seek(0)
    return send_file(buf, mimetype='application/pdf', as_attachment=True,
                     download_name=f'{name}_{date.today()}.pdf')

# ═══════════════════════════════════════════════════════════════════════════════
# ADMIN
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/admin/users')
@role_required('admin')
def admin_users():
    if current_user.is_superadmin:
        users = User.query.order_by(User.created_at.desc()).all()
        depts = Department.query.order_by(Department.name).all()
    else:
        users = User.query.filter_by(dept_id=current_user.dept_id, is_superadmin=False).order_by(User.created_at.desc()).all()
        depts = [current_user.dept] if current_user.dept else []
    return render_template('admin/users.html', users=users, ROLES=ROLES, depts=depts)

@app.route('/admin/users/create', methods=['POST'])
@role_required('admin')
def admin_users_create():
    dept_id_v = request.form.get('dept_id')
    if not current_user.is_superadmin:
        dept_id_v = str(current_user.dept_id)
    role_v = request.form.get('role','staff')
    if role_v == 'superadmin' and not current_user.is_superadmin:
        role_v = 'admin'
    u = User(
        username   = request.form['username'].strip().lower(),
        email      = request.form['email'].strip(),
        full_name  = request.form['full_name'].strip(),
        department = request.form.get('department',''),
        dept_id    = int(dept_id_v) if dept_id_v else None,
        role       = role_v,
    )
    u.set_password(request.form['password'])
    db.session.add(u)
    db.session.commit()
    log_action('create_user', 'admin', u.id, f'Created: {u.username}')
    flash(f'User {u.username} created.', 'success')
    return redirect(url_for('admin_users'))

@app.route('/admin/users/<int:uid>/toggle', methods=['POST'])
@role_required('admin')
def admin_user_toggle(uid):
    u = User.query.get_or_404(uid)
    if u.is_superadmin and not current_user.is_superadmin:
        abort(403)
    if not current_user.is_superadmin and u.dept_id != current_user.dept_id:
        abort(403)
    u.is_active = not u.is_active
    db.session.commit()
    flash(f'User {u.username} {"activated" if u.is_active else "deactivated"}.', 'info')
    return redirect(url_for('admin_users'))

@app.route('/admin/users/<int:uid>/reset', methods=['POST'])
@role_required('admin')
def admin_user_reset(uid):
    u = User.query.get_or_404(uid)
    if u.is_superadmin and not current_user.is_superadmin:
        abort(403)
    if not current_user.is_superadmin and u.dept_id != current_user.dept_id:
        abort(403)
    u.set_password(request.form['new_password'])
    db.session.commit()
    flash(f'Password reset for {u.username}.', 'success')
    return redirect(url_for('admin_users'))

@app.route('/admin/activity')
@role_required('admin')
def admin_activity():
    logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(200).all()
    return render_template('admin/activity.html', logs=logs)

# ═══════════════════════════════════════════════════════════════════════════════
# PROFILE
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/profile', methods=['GET','POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_user.full_name  = request.form.get('full_name', current_user.full_name)
        current_user.email      = request.form.get('email', current_user.email)
        current_user.department = request.form.get('department', current_user.department)
        if request.form.get('new_password'):
            if current_user.check_password(request.form.get('current_password','')):
                current_user.set_password(request.form['new_password'])
            else:
                flash('Current password incorrect.', 'danger')
                return redirect(url_for('profile'))
        db.session.commit()
        flash('Profile updated.', 'success')
    return render_template('profile.html')

# ═══════════════════════════════════════════════════════════════════════════════
# API helpers (JSON)
# ═══════════════════════════════════════════════════════════════════════════════
@app.route('/api/search/letters')
@login_required
def api_letters():
    q = request.args.get('q','')
    items = Letter.query.filter(Letter.subject.ilike(f'%{q}%')).limit(10).all()
    return jsonify([{'id': l.id, 'ref': l.ref_number, 'subject': l.subject} for l in items])



# ═══════════════════════════════════════════════════════════════════════════════
# DOCUMENT SHARING
# ═══════════════════════════════════════════════════════════════════════════════
import secrets as _secrets
from datetime import timedelta

@app.route('/share/create', methods=['POST'])
@login_required
def share_create():
    file_path  = request.form.get('file_path','').strip()
    permission = request.form.get('permission', 'view')
    expiry_h   = int(request.form.get('expiry', '168'))   # default 7 days
    max_uses   = int(request.form.get('max_uses', '0'))
    note       = request.form.get('note','').strip()
    module     = request.form.get('module','')
    record_id  = request.form.get('record_id','')

    if not file_path:
        return jsonify({'error': 'No file specified'}), 400

    # Security: must be under UPLOAD_FOLDER
    full = os.path.join(app.config['UPLOAD_FOLDER'], file_path)
    if not os.path.abspath(full).startswith(os.path.abspath(app.config['UPLOAD_FOLDER'])):
        return jsonify({'error': 'Invalid path'}), 403
    if not os.path.isfile(full):
        return jsonify({'error': 'File not found'}), 404

    token = _secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(hours=expiry_h) if expiry_h > 0 else None

    link = SharedLink(
        token      = token,
        file_path  = file_path,
        filename   = os.path.basename(file_path),
        module     = module,
        record_id  = int(record_id) if record_id else None,
        permission = permission,
        created_by = current_user.id,
        note       = note,
        expires_at = expires,
        max_uses   = max_uses,
    )
    db.session.add(link)
    db.session.commit()
    log_action('share_create', module or 'share', link.id, f'token:{token[:8]}... perm:{permission}')

    share_url = request.host_url.rstrip('/') + url_for('share_view', token=token)
    return jsonify({'url': share_url, 'token': token, 'permission': permission})


@app.route('/share/<token>')
def share_view(token):
    """Public share page — no login required."""
    link = SharedLink.query.filter_by(token=token, is_active=True).first_or_404()

    # Check expiry
    if link.expires_at and datetime.now(timezone.utc) > link.expires_at:
        return render_template('share/expired.html', reason='This link has expired.'), 410

    # Check use limit
    if link.max_uses > 0 and link.use_count >= link.max_uses:
        return render_template('share/expired.html', reason='This link has reached its maximum uses.'), 410

    # Increment use count
    link.use_count += 1
    db.session.commit()

    ext = link.filename.rsplit('.', 1)[-1].lower() if link.filename else ''
    return render_template('share/view.html', link=link, ext=ext, token=token)


@app.route('/share/<token>/file')
def share_file(token):
    """Serve the actual file for a shared link."""
    link = SharedLink.query.filter_by(token=token, is_active=True).first_or_404()

    if link.expires_at and datetime.now(timezone.utc) > link.expires_at:
        abort(410)
    if link.max_uses > 0 and link.use_count > link.max_uses:
        abort(410)

    full = os.path.join(app.config['UPLOAD_FOLDER'], link.file_path)
    if not os.path.isfile(full):
        abort(404)

    as_attachment = request.args.get('dl') == '1' and link.permission == 'download'
    return send_file(full, as_attachment=as_attachment,
                     download_name=link.filename)


@app.route('/share/manage')
@login_required
def share_manage():
    if current_user.is_superadmin or current_user.role == 'admin':
        links = SharedLink.query.order_by(SharedLink.created_at.desc()).all()
    else:
        links = SharedLink.query.filter_by(created_by=current_user.id)                                .order_by(SharedLink.created_at.desc()).all()
    return render_template('share/manage.html', links=links)


@app.route('/share/<token>/revoke', methods=['POST'])
@login_required
def share_revoke(token):
    link = SharedLink.query.filter_by(token=token).first_or_404()
    if link.created_by != current_user.id and current_user.role != 'admin':
        abort(403)
    link.is_active = False
    db.session.commit()
    flash('Link revoked.', 'success')
    return redirect(url_for('share_manage'))



# ═══════════════════════════════════════════════════════════════════════════════
# DEPARTMENTS  (superadmin only)
# ═══════════════════════════════════════════════════════════════════════════════

def superadmin_required(f):
    from functools import wraps as _wraps
    @_wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.is_superadmin:
            abort(403)
        return f(*args, **kwargs)
    return decorated

@app.route('/departments')
@superadmin_required
def depts():
    items = Department.query.order_by(Department.name).all()
    return render_template('departments/index.html', items=items)

@app.route('/departments/new', methods=['GET','POST'])
@superadmin_required
def dept_new():
    if request.method == 'POST':
        d = Department(
            name        = request.form['name'].strip(),
            code        = request.form['code'].strip().upper(),
            description = request.form.get('description','').strip(),
            head_name   = request.form.get('head_name','').strip(),
        )
        db.session.add(d)
        db.session.commit()
        log_action('create', 'departments', d.id, d.name)
        flash(f'Department "{d.name}" created.', 'success')
        return redirect(url_for('depts'))
    return render_template('departments/form.html', dept=None)

@app.route('/departments/<int:did>/edit', methods=['GET','POST'])
@superadmin_required
def dept_edit(did):
    d = Department.query.get_or_404(did)
    if request.method == 'POST':
        d.name        = request.form['name'].strip()
        d.code        = request.form['code'].strip().upper()
        d.description = request.form.get('description','').strip()
        d.head_name   = request.form.get('head_name','').strip()
        db.session.commit()
        log_action('edit', 'departments', did)
        flash('Department updated.', 'success')
        return redirect(url_for('depts'))
    return render_template('departments/form.html', dept=d)


@app.route('/departments/<int:did>/delete', methods=['POST'])
@superadmin_required
def dept_delete(did):
    d = Department.query.get_or_404(did)
    # Move users to no department before deleting
    User.query.filter_by(dept_id=did).update({'dept_id': None})
    for model in (Letter, Memo, Dispatch, MoMoTransaction,
                  Expense, Purchase, Imprest, Reimbursement):
        model.query.filter_by(dept_id=did).update({'dept_id': None})
    db.session.delete(d)
    db.session.commit()
    log_action('delete', 'departments', did, f'Deleted dept: {d.name}')
    flash(f'Department "{d.name}" deleted.', 'success')
    return redirect(url_for('depts'))


@app.route('/admin/users/<int:uid>/delete', methods=['POST'])
@role_required('admin')
def admin_user_delete(uid):
    u = User.query.get_or_404(uid)
    if u.id == current_user.id:
        flash('You cannot delete your own account.', 'danger')
        return redirect(url_for('admin_users'))
    if u.is_superadmin and not current_user.is_superadmin:
        abort(403)
    if not current_user.is_superadmin and u.dept_id != current_user.dept_id:
        abort(403)
    username = u.username
    # Nullify FK references before deleting
    db.session.execute(db.text('UPDATE letters SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE letters SET assigned_to=NULL WHERE assigned_to=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE memos SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE dispatches SET dispatched_by=NULL WHERE dispatched_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE momo_transactions SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE expenses SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE expenses SET approved_by=NULL WHERE approved_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE purchases SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE imprests SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE reimbursements SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE reimbursements SET approved_by=NULL WHERE approved_by=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE activity_logs SET user_id=NULL WHERE user_id=:uid'), {'uid': uid})
    db.session.execute(db.text('UPDATE shared_links SET created_by=NULL WHERE created_by=:uid'), {'uid': uid})
    db.session.delete(u)
    db.session.commit()
    log_action('delete_user', 'admin', uid, f'Deleted user: {username}')
    flash(f'User "{username}" deleted.', 'success')
    return redirect(url_for('admin_users'))


@app.route('/departments/<int:did>/toggle', methods=['POST'])
@superadmin_required
def dept_toggle(did):
    d = Department.query.get_or_404(did)
    d.is_active = not d.is_active
    db.session.commit()
    flash(f'Department {"activated" if d.is_active else "deactivated"}.', 'info')
    return redirect(url_for('depts'))


# ═══════════════════════════════════════════════════════════════════════════════
# USER EDIT
# ═══════════════════════════════════════════════════════════════════════════════

@app.route('/admin/users/<int:uid>/edit', methods=['GET','POST'])
@role_required('admin')
def admin_user_edit(uid):
    u = User.query.get_or_404(uid)
    if u.is_superadmin and not current_user.is_superadmin:
        abort(403)
    if not current_user.is_superadmin and u.dept_id != current_user.dept_id:
        abort(403)
    if request.method == 'POST':
        u.full_name  = request.form.get('full_name', u.full_name).strip()
        u.email      = request.form.get('email', u.email).strip()
        new_uname = request.form.get('username', '').strip().lower()
        if new_uname and new_uname != u.username:
            if User.query.filter(User.username == new_uname, User.id != u.id).first():
                flash('Username already taken.', 'danger')
                depts = Department.query.all() if current_user.is_superadmin else []
                return render_template('admin/user_edit.html', u=u, ROLES=ROLES, depts=depts)
            u.username = new_uname
        u.department = request.form.get('department', u.department or '')
        role_v = request.form.get('role', u.role)
        if role_v == 'superadmin' and not current_user.is_superadmin:
            role_v = u.role
        u.role = role_v
        if current_user.is_superadmin:
            dept_v = request.form.get('dept_id')
            if dept_v: u.dept_id = int(dept_v)
        if request.form.get('new_password'):
            u.set_password(request.form['new_password'])
        db.session.commit()
        log_action('edit_user', 'admin', uid, f'Edited: {u.username}')
        flash(f'User {u.username} updated.', 'success')
        return redirect(url_for('admin_users'))
    depts = Department.query.all() if current_user.is_superadmin else []
    return render_template('admin/user_edit.html', u=u, ROLES=ROLES, depts=depts)


# ═══════════════════════════════════════════════════════════════════════════════
# BACKUP & RESTORE
# ═══════════════════════════════════════════════════════════════════════════════

BACKUP_DIR = '/opt/itdadmin/backups'

def _model_to_dict(obj):
    d = {}
    for c in obj.__table__.columns:
        val = getattr(obj, c.name)
        d[c.name] = val.isoformat() if hasattr(val, 'isoformat') else val
    return d

def _export_dept_json(dept_id):
    import json as _json
    return {
        'version': '1', 'dept_id': dept_id,
        'exported_at': datetime.now(timezone.utc).isoformat(),
        'letters':        [_model_to_dict(r) for r in Letter.query.filter_by(dept_id=dept_id).all()],
        'memos':          [_model_to_dict(r) for r in Memo.query.filter_by(dept_id=dept_id).all()],
        'dispatches':     [_model_to_dict(r) for r in Dispatch.query.filter_by(dept_id=dept_id).all()],
        'momo':           [_model_to_dict(r) for r in MoMoTransaction.query.filter_by(dept_id=dept_id).all()],
        'expenses':       [_model_to_dict(r) for r in Expense.query.filter_by(dept_id=dept_id).all()],
        'purchases':      [_model_to_dict(r) for r in Purchase.query.filter_by(dept_id=dept_id).all()],
        'imprests':       [_model_to_dict(r) for r in Imprest.query.filter_by(dept_id=dept_id).all()],
        'reimbursements': [_model_to_dict(r) for r in Reimbursement.query.filter_by(dept_id=dept_id).all()],
    }

def _import_dept_json(data, dept_id):
    import decimal, json as _json
    from datetime import date as _date, datetime as _dt
    model_map = {
        'letters': Letter, 'memos': Memo, 'dispatches': Dispatch,
        'momo': MoMoTransaction, 'expenses': Expense, 'purchases': Purchase,
        'imprests': Imprest, 'reimbursements': Reimbursement, 'requisitions': Requisition, 'petty_cash': PettyCash,
    }
    for model in model_map.values():
        model.query.filter_by(dept_id=dept_id).delete()
    db.session.commit()
    for key, model in model_map.items():
        for row in data.get(key, []):
            obj = model()
            for col in model.__table__.columns:
                if col.name not in row: continue
                val = row[col.name]
                if val is None: setattr(obj, col.name, None); continue
                ct = str(col.type)
                if 'DATE' in ct and 'TIME' not in ct:
                    try: setattr(obj, col.name, _date.fromisoformat(str(val)[:10]))
                    except: setattr(obj, col.name, None)
                elif 'TIMESTAMP' in ct or 'DATETIME' in ct:
                    try: setattr(obj, col.name, _dt.fromisoformat(str(val).replace('Z','+00:00')))
                    except: setattr(obj, col.name, None)
                elif 'NUMERIC' in ct or 'DECIMAL' in ct:
                    try: setattr(obj, col.name, decimal.Decimal(str(val)))
                    except: setattr(obj, col.name, None)
                else: setattr(obj, col.name, val)
            db.session.add(obj)
    db.session.commit()


@app.route('/backup')
@role_required('admin')
def backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    files = []
    for fn in sorted(os.listdir(BACKUP_DIR), reverse=True):
        if fn.endswith('.tar.gz'):
            fp = os.path.join(BACKUP_DIR, fn)
            files.append({'name': fn, 'size': os.path.getsize(fp),
                          'mtime': datetime.fromtimestamp(os.path.getmtime(fp)).strftime('%d %b %Y %H:%M')})
    if not current_user.is_superadmin:
        dc = current_user.dept.code if current_user.dept else ''
        files = [f for f in files if f'dept_{dc}_' in f['name']]
    return render_template('backup/index.html', files=files)


@app.route('/backup/create', methods=['POST'])
@role_required('admin')
def backup_create():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    try:
        if current_user.is_superadmin:
            dump_file = f'/tmp/astra_db_{ts}.sql'
            env = os.environ.copy()
            from urllib.parse import urlparse
            _db_url = os.environ.get('DATABASE_URL', '')
            env['PGPASSWORD'] = urlparse(_db_url).password or ''
            r = subprocess.run(['pg_dump','-U','itdadmin','-d','itdadmin_db','-f',dump_file],
                               env=env, capture_output=True)
            if r.returncode != 0:
                flash(f'pg_dump failed: {r.stderr.decode()[:200]}', 'danger')
                return redirect(url_for('backup'))
            archive_name = f'astra_full_{ts}.tar.gz'
            archive_path = os.path.join(BACKUP_DIR, archive_name)
            with tarfile.open(archive_path, 'w:gz') as tar:
                tar.add(dump_file, arcname='astra_db.sql')
                if os.path.exists(app.config['UPLOAD_FOLDER']):
                    tar.add(app.config['UPLOAD_FOLDER'], arcname='uploads')
            os.remove(dump_file)
        else:
            dept = current_user.dept
            if not dept:
                flash('No department assigned to your account.', 'danger')
                return redirect(url_for('backup'))
            archive_name = f'astra_dept_{dept.code}_{ts}.tar.gz'
            archive_path = os.path.join(BACKUP_DIR, archive_name)
            data = _export_dept_json(current_user.dept_id)
            json_tmp = f'/tmp/astra_dept_{ts}.json'
            import json as _json
            with open(json_tmp, 'w') as jf: _json.dump(data, jf, indent=2, default=str)
            with tarfile.open(archive_path, 'w:gz') as tar:
                tar.add(json_tmp, arcname='records.json')
                if os.path.exists(app.config['UPLOAD_FOLDER']):
                    tar.add(app.config['UPLOAD_FOLDER'], arcname='uploads')
            os.remove(json_tmp)
        log_action('backup_create', 'backup', details=archive_name)
        flash(f'Backup created: {archive_name}', 'success')
    except Exception as ex:
        flash(f'Backup failed: {str(ex)}', 'danger')
    return redirect(url_for('backup'))


@app.route('/backup/download/<path:filename>')
@role_required('admin')
def backup_download(filename):
    fpath = os.path.join(BACKUP_DIR, os.path.basename(filename))
    if not os.path.isfile(fpath): abort(404)
    if not current_user.is_superadmin:
        dc = current_user.dept.code if current_user.dept else ''
        if f'dept_{dc}_' not in filename: abort(403)
    return send_file(fpath, as_attachment=True, download_name=filename)


@app.route('/backup/restore', methods=['POST'])
@role_required('admin')
def backup_restore():
    if 'backup_file' not in request.files:
        flash('No file uploaded.', 'danger')
        return redirect(url_for('backup'))
    f = request.files['backup_file']
    if not f.filename.endswith('.tar.gz'):
        flash('File must be a .tar.gz archive.', 'danger')
        return redirect(url_for('backup'))
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    tmp = f'/tmp/restore_{ts}.tar.gz'
    restore_dir = f'/tmp/astra_restore_{ts}'
    f.save(tmp)
    try:
        os.makedirs(restore_dir, exist_ok=True)
        with tarfile.open(tmp, 'r:gz') as tar:
            names = tar.getnames()
            if 'astra_db.sql' in names:
                if not current_user.is_superadmin:
                    flash('Only Super Administrator can restore a full backup.', 'danger')
                    return redirect(url_for('backup'))
                tar.extractall(restore_dir)
                env = os.environ.copy()
                from urllib.parse import urlparse as _urlparse
                _db_url2 = os.environ.get('DATABASE_URL', '')
                env['PGPASSWORD'] = _urlparse(_db_url2).password or ''
                subprocess.run(['psql','-U','itdadmin','-d','itdadmin_db',
                                '-f',os.path.join(restore_dir,'astra_db.sql')], env=env)
                src_up = os.path.join(restore_dir, 'uploads')
                if os.path.exists(src_up):
                    shutil.rmtree(app.config['UPLOAD_FOLDER'], ignore_errors=True)
                    shutil.move(src_up, app.config['UPLOAD_FOLDER'])
                flash('Full restore completed. Please log in again.', 'success')
                logout_user()
                return redirect(url_for('login'))
            elif 'records.json' in names:
                tar.extractall(restore_dir)
                import json as _json
                with open(os.path.join(restore_dir, 'records.json')) as jf:
                    data = _json.load(jf)
                if not current_user.is_superadmin and str(data.get('dept_id')) != str(current_user.dept_id):
                    flash('This backup belongs to a different department.', 'danger')
                    return redirect(url_for('backup'))
                _import_dept_json(data, data['dept_id'])
                src_up = os.path.join(restore_dir, 'uploads')
                if os.path.exists(src_up):
                    shutil.rmtree(app.config['UPLOAD_FOLDER'], ignore_errors=True)
                    shutil.move(src_up, app.config['UPLOAD_FOLDER'])
                flash('Department data restored successfully.', 'success')
            else:
                flash('Unrecognised backup format.', 'danger')
    except Exception as ex:
        flash(f'Restore failed: {str(ex)}', 'danger')
    finally:
        if os.path.exists(tmp): os.remove(tmp)
        shutil.rmtree(restore_dir, ignore_errors=True)
    return redirect(url_for('backup'))


# ── File serving (authenticated) ─────────────────────────────────────────────
@app.route('/uploads/<path:filepath>')
@login_required
def serve_upload(filepath):
    upload_dir = app.config['UPLOAD_FOLDER']
    full = os.path.join(upload_dir, filepath)
    if not os.path.abspath(full).startswith(os.path.abspath(upload_dir)):
        abort(403)  # path traversal guard
    if not os.path.isfile(full):
        abort(404)
    return send_file(full)

@app.errorhandler(403)
def forbidden(e):
    return render_template('errors/403.html'), 403

@app.errorhandler(404)
def not_found(e):
    return render_template('errors/404.html'), 404

if __name__ == '__main__':
    app.run(debug=False)

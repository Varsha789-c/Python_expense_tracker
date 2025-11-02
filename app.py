from flask import Flask, render_template, redirect, request, session, url_for, flash, jsonify, send_file
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
import csv, io
import config

app = Flask(__name__)
app.config.from_object(config.Config)

# ✅ MySQL connection
db = mysql.connector.connect(
    host="localhost",
    user="root",               # ← your MySQL username
    password="varsha",  # ← replace with your actual password
    database="expense_tracker" # ← your database name
)

# --------- Helper Functions ---------
def query_db(query, args=(), one=False):
    cur = db.cursor(dictionary=True)
    cur.execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv


def get_monthly_category_totals(user_id, year, month):
    q = """SELECT category, SUM(amount) as total
           FROM expenses
           WHERE user_id=%s AND YEAR(date)=%s AND MONTH(date)=%s
           GROUP BY category"""
    rows = query_db(q, (user_id, year, month))
    return {r['category']: float(r['total']) for r in rows}


def get_monthly_total(user_id, year, month):
    q = """SELECT SUM(amount) as total FROM expenses
           WHERE user_id=%s AND YEAR(date)=%s AND MONTH(date)=%s"""
    row = query_db(q, (user_id, year, month), one=True)
    return float(row['total']) if row and row['total'] is not None else 0.0


def get_budgets(user_id):
    q = "SELECT * FROM budgets WHERE user_id=%s"
    rows = query_db(q, (user_id,))
    overall = None
    category = {}
    for r in rows:
        if r['category'] is None:
            overall = float(r['amount'])
        else:
            category[r['category']] = float(r['amount'])
    return overall, category


# --------- Routes ---------
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        email = request.form['email'].strip()
        password = request.form['password']
        if not username or not password:
            flash('Username and password required', 'danger')
            return redirect(url_for('register'))

        pw_hash = generate_password_hash(password)
        cur = db.cursor()
        try:
            cur.execute("INSERT INTO users (username, email, password_hash) VALUES (%s,%s,%s)",
                        (username, email, pw_hash))
            db.commit()
            flash('Registered! Please log in.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.rollback()
            flash('Error: ' + str(e), 'danger')
        finally:
            cur.close()
    return render_template('register.html')


@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        user = query_db('SELECT * FROM users WHERE username=%s', (username,), one=True)
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            flash('Logged in successfully!', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid username/password', 'danger')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out', 'info')
    return redirect(url_for('login'))


@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    today = date.today()
    year, month = today.year, today.month
    category_totals = get_monthly_category_totals(user_id, year, month)
    total = get_monthly_total(user_id, year, month)
    overall_budget, category_budgets = get_budgets(user_id)

    alerts = []
    for cat, spent in category_totals.items():
        if cat in category_budgets:
            bud = category_budgets[cat]
            pct = (spent / bud) * 100 if bud > 0 else 0
            if pct >= 100:
                alerts.append({'type':'danger', 'text':f'Exceeded budget for {cat} ({spent:.2f}/{bud:.2f})'})
            elif pct >= 85:
                alerts.append({'type':'warning', 'text':f'{pct:.0f}% used for {cat} ({spent:.2f}/{bud:.2f})'})

    if overall_budget is not None:
        pct_overall = (total / overall_budget) * 100 if overall_budget > 0 else 0
        if pct_overall >= 100:
            alerts.append({'type':'danger','text':f'Exceeded overall budget ({total:.2f}/{overall_budget:.2f})'})
        elif pct_overall >= 85:
            alerts.append({'type':'warning','text':f'{pct_overall:.0f}% of overall budget used ({total:.2f}/{overall_budget:.2f})'})

    labels = list(category_totals.keys())
    values = list(category_totals.values())
    return render_template('dashboard.html',
                           labels=labels, values=values,
                           alerts=alerts, total=total,
                           overall_budget=overall_budget, category_budgets=category_budgets)


@app.route('/add', methods=['GET','POST'])
def add_expense():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    if request.method == 'POST':
        user_id = session['user_id']
        category = request.form['category'].strip()
        amount = request.form['amount']
        description = request.form.get('description','').strip()
        date_str = request.form['date']

        try:
            dt = datetime.strptime(date_str, '%Y-%m-%d').date()
        except:
            flash('Invalid date format', 'danger')
            return redirect(url_for('add_expense'))

        cur = db.cursor()
        cur.execute("INSERT INTO expenses (user_id, category, amount, date, description) VALUES (%s,%s,%s,%s,%s)",
                    (user_id, category, amount, dt, description))
        db.commit()
        cur.close()
        flash('Expense added successfully!', 'success')
        return redirect(url_for('dashboard'))

    return render_template('add_expense.html')


@app.route('/expenses')
def view_expenses():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    user_id = session['user_id']
    rows = query_db('SELECT * FROM expenses WHERE user_id=%s ORDER BY date DESC LIMIT 500', (user_id,))
    return render_template('view_expenses.html', expenses=rows)


@app.route('/budgets', methods=['GET','POST'])
def manage_budgets():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    if request.method == 'POST':
        category = request.form.get('category') or None
        amount = request.form.get('amount')

        try:
            amt = float(amount)
        except:
            flash('Invalid amount', 'danger')
            return redirect(url_for('manage_budgets'))

        cur = db.cursor()
        if category is None:
            cur.execute('DELETE FROM budgets WHERE user_id=%s AND category IS NULL', (user_id,))
            cur.execute('INSERT INTO budgets (user_id, category, amount) VALUES (%s, NULL, %s)', (user_id, amt))
        else:
            cur.execute('DELETE FROM budgets WHERE user_id=%s AND category=%s', (user_id, category))
            cur.execute('INSERT INTO budgets (user_id, category, amount) VALUES (%s, %s, %s)', (user_id, category, amt))

        db.commit()
        cur.close()
        flash('Budget saved successfully!', 'success')
        return redirect(url_for('manage_budgets'))

    overall, category_budgets = get_budgets(user_id)
    return render_template('budgets.html', overall=overall, category_budgets=category_budgets)


@app.route('/export.csv')
def export_csv():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    rows = query_db('SELECT category, amount, date, description FROM expenses WHERE user_id=%s ORDER BY date DESC', (user_id,))
    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['category','amount','date','description'])
    for r in rows:
        cw.writerow([r['category'], float(r['amount']), r['date'].strftime('%Y-%m-%d'), r['description']])

    output = io.BytesIO()
    output.write(si.getvalue().encode('utf-8'))
    output.seek(0)
    return send_file(output, mimetype='text/csv', as_attachment=True, download_name='expenses.csv')


if __name__ == '__main__':
    app.run(debug=True)

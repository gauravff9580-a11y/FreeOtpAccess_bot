from flask import Flask, render_template, request, jsonify, redirect, url_for, session
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_cors import CORS
from functools import wraps
import json
from datetime import datetime
import pytz
from config import config
from database import db

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
CORS(app)

# Flask-Login setup
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'admin_login'

IST = pytz.timezone('Asia/Kolkata')

# Admin User class
class AdminUser(UserMixin):
    def __init__(self, id):
        self.id = id

@login_manager.user_loader
def load_user(user_id):
    if user_id == config.ADMIN_USERNAME:
        return AdminUser(user_id)
    return None

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        if username == config.ADMIN_USERNAME and password == config.ADMIN_PASSWORD:
            user = AdminUser(username)
            login_user(user)
            return redirect(url_for('dashboard'))
        
        return render_template('admin_login.html', error='Invalid credentials')
    
    return render_template('admin_login.html')

@app.route('/admin/logout')
@login_required
def admin_logout():
    logout_user()
    return redirect(url_for('admin_login'))

@app.route('/admin/')
@admin_required
def dashboard():
    # Get statistics
    total_users = db.get_user_count()
    total_withdrawals = db.withdrawals.count_documents({})
    pending_withdrawals = db.withdrawals.count_documents({"status": "pending"})
    today_stats = db.get_today_referrals()
    top_referrers = db.get_top_referrers(10)
    
    return render_template('dashboard.html',
                         total_users=total_users,
                         total_withdrawals=total_withdrawals,
                         pending_withdrawals=pending_withdrawals,
                         today_referrals=today_stats['count'],
                         today_amount=today_stats['total_amount'],
                         top_referrers=top_referrers)

@app.route('/admin/users')
@admin_required
def users_list():
    page = int(request.args.get('page', 1))
    limit = 50
    skip = (page - 1) * limit
    
    all_users = list(db.users.find().sort("created_at", -1).skip(skip).limit(limit))
    
    # Convert ObjectId to string for JSON serialization
    for user in all_users:
        user['_id'] = str(user['_id'])
        user['created_at'] = user['created_at'].strftime('%Y-%m-%d %H:%M:%S') if 'created_at' in user else ''
    
    return render_template('users.html', users=all_users, page=page)

@app.route('/admin/withdrawals')
@admin_required
def withdrawals_list():
    status = request.args.get('status', 'pending')
    withdrawals = db.get_withdrawals(status)
    
    # Get user info for each withdrawal
    for withdrawal in withdrawals:
        user = db.get_user(withdrawal['user_id'])
        withdrawal['user_info'] = {
            'username': user.get('username'),
            'first_name': user.get('first_name')
        } if user else {}
        withdrawal['_id'] = str(withdrawal['_id'])
        withdrawal['created_at'] = withdrawal['created_at'].strftime('%Y-%m-%d %H:%M:%S')
        withdrawal['updated_at'] = withdrawal['updated_at'].strftime('%Y-%m-%d %H:%M:%S') if 'updated_at' in withdrawal else ''
    
    return render_template('withdrawals.html', withdrawals=withdrawals, status=status)

@app.route('/admin/settings', methods=['GET', 'POST'])
@admin_required
def settings():
    if request.method == 'POST':
        # Update settings
        settings_data = {
            "referral_reward": int(request.form.get('referral_reward', 3)),
            "min_referrals_for_withdrawal": int(request.form.get('min_referrals', 5)),
            "required_channels": json.loads(request.form.get('channels', '[]'))
        }
        
        db.update_settings(settings_data)
        return jsonify({"success": True, "message": "Settings updated successfully"})
    
    current_settings = db.get_settings()
    return render_template('settings.html', settings=current_settings)

# API Endpoints
@app.route('/api/withdrawal/<withdrawal_id>/<action>', methods=['POST'])
@admin_required
def update_withdrawal(withdrawal_id, action):
    if action not in ['approve', 'reject']:
        return jsonify({"error": "Invalid action"}), 400
    
    status = "approved" if action == "approve" else "rejected"
    
    # Update withdrawal status
    result = db.update_withdrawal_status(withdrawal_id, status, current_user.id)
    
    if result.modified_count:
        # Get withdrawal details
        withdrawal = db.withdrawals.find_one({"_id": withdrawal_id})
        if withdrawal and status == "rejected":
            # Refund amount to user
            user = db.get_user(withdrawal['user_id'])
            if user:
                db.update_user(withdrawal['user_id'], {
                    "$inc": {
                        "wallet_balance": withdrawal['amount'],
                        "withdrawal_count": -1
                    }
                })
        
        return jsonify({"success": True, "message": f"Withdrawal {status} successfully"})
    
    return jsonify({"error": "Withdrawal not found"}), 404

@app.route('/api/stats')
@admin_required
def get_stats():
    total_users = db.get_user_count()
    total_withdrawals = db.withdrawals.count_documents({})
    pending_withdrawals = db.withdrawals.count_documents({"status": "pending"})
    today_stats = db.get_today_referrals()
    
    return jsonify({
        "total_users": total_users,
        "total_withdrawals": total_withdrawals,
        "pending_withdrawals": pending_withdrawals,
        "today_referrals": today_stats['count'],
        "today_amount": today_stats['total_amount']
    })

@app.route('/api/users/search')
@admin_required
def search_users():
    query = request.args.get('q', '')
    
    if query.isdigit():
        # Search by user_id
        users = list(db.users.find({"user_id": int(query)}))
    else:
        # Search by username or name
        users = list(db.users.find({
            "$or": [
                {"username": {"$regex": query, "$options": "i"}},
                {"first_name": {"$regex": query, "$options": "i"}}
            ]
        }).limit(50))
    
    # Convert for JSON
    for user in users:
        user['_id'] = str(user['_id'])
        user['created_at'] = user['created_at'].strftime('%Y-%m-%d %H:%M:%S') if 'created_at' in user else ''
    
    return jsonify(users)

if __name__ == '__main__':
    app.run(debug=True, port=5000)
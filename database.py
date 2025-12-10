from pymongo import MongoClient, DESCENDING
from datetime import datetime
import pytz
from config import config

IST = pytz.timezone('Asia/Kolkata')

class Database:
    def __init__(self):
        self.client = MongoClient(config.MONGODB_URI)
        self.db = self.client[config.DATABASE_NAME]
        self.users = self.db.users
        self.withdrawals = self.db.withdrawals
        self.settings = self.db.settings
        self._initialize_database()
    
    def _initialize_database(self):
        # Create indexes
        self.users.create_index("user_id", unique=True)
        self.users.create_index("referral_code", unique=True, sparse=True)
        self.withdrawals.create_index([("user_id", 1), ("status", 1)])
        
        # Initialize settings if not exists
        if not self.settings.find_one():
            self.settings.insert_one({
                "referral_reward": config.REFERRAL_REWARD,
                "min_referrals_for_withdrawal": config.MIN_REFERRALS_FOR_WITHDRAWAL,
                "required_channels": config.REQUIRED_CHANNELS,
                "updated_at": datetime.now(IST)
            })
    
    # User Operations
    def get_user(self, user_id):
        return self.users.find_one({"user_id": user_id})
    
    def create_user(self, user_data):
        user_data.update({
            "created_at": datetime.now(IST),
            "wallet_balance": 0,
            "total_referrals": 0,
            "successful_referrals": 0,
            "referral_code": f"REF{user_data['user_id']}",
            "joined_channels": [],
            "has_withdrawn": False,
            "withdrawal_count": 0
        })
        return self.users.insert_one(user_data)
    
    def update_user(self, user_id, update_data):
        return self.users.update_one(
            {"user_id": user_id},
            {"$set": update_data}
        )
    
    def increment_referral_count(self, user_id):
        return self.users.update_one(
            {"user_id": user_id},
            {
                "$inc": {
                    "total_referrals": 1,
                    "successful_referrals": 1,
                    "wallet_balance": self.get_settings()["referral_reward"]
                }
            }
        )
    
    # Withdrawal Operations
    def create_withdrawal(self, user_id, amount):
        withdrawal = {
            "user_id": user_id,
            "amount": amount,
            "status": "pending",  # pending, approved, rejected
            "created_at": datetime.now(IST),
            "updated_at": datetime.now(IST)
        }
        return self.withdrawals.insert_one(withdrawal)
    
    def get_withdrawals(self, status=None):
        query = {}
        if status:
            query["status"] = status
        return list(self.withdrawals.find(query).sort("created_at", DESCENDING))
    
    def update_withdrawal_status(self, withdrawal_id, status, admin_id):
        return self.withdrawals.update_one(
            {"_id": withdrawal_id},
            {
                "$set": {
                    "status": status,
                    "updated_at": datetime.now(IST),
                    "admin_id": admin_id
                }
            }
        )
    
    # Settings Operations
    def get_settings(self):
        return self.settings.find_one()
    
    def update_settings(self, settings):
        settings["updated_at"] = datetime.now(IST)
        return self.settings.update_one({}, {"$set": settings})
    
    # Analytics
    def get_all_users(self, limit=100):
        return list(self.users.find().sort("created_at", DESCENDING).limit(limit))
    
    def get_top_referrers(self, limit=10):
        pipeline = [
            {"$sort": {"successful_referrals": -1}},
            {"$limit": limit},
            {"$project": {
                "user_id": 1,
                "username": 1,
                "first_name": 1,
                "successful_referrals": 1,
                "wallet_balance": 1
            }}
        ]
        return list(self.users.aggregate(pipeline))
    
    def get_user_count(self):
        return self.users.count_documents({})
    
    def get_today_referrals(self):
        today_start = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
        pipeline = [
            {"$match": {"created_at": {"$gte": today_start}}},
            {"$group": {
                "_id": None,
                "count": {"$sum": 1},
                "total_amount": {"$sum": "$amount"}
            }}
        ]
        result = list(self.withdrawals.aggregate(pipeline))
        return result[0] if result else {"count": 0, "total_amount": 0}

db = Database()
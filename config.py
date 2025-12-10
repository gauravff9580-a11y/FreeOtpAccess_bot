import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Bot Configuration
    BOT_TOKEN = os.getenv("BOT_TOKEN")
    ADMIN_ID = int(os.getenv("ADMIN_ID", 0))
    
    # Database Configuration
    MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    DATABASE_NAME = "telegram_referral_bot"
    
    # Admin Panel
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
    SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-here")
    
    # Bot Settings (Defaults)
    REFERRAL_REWARD = 3  # ₹3 per referral
    MIN_REFERRALS_FOR_WITHDRAWAL = 5
    MIN_WITHDRAWAL_AMOUNT = 15  # ₹15 (5 referrals * ₹3)
    
    # Required Channels (Format: @username or https://t.me/username)
    REQUIRED_CHANNELS = [
        {"id": "@derox_X_bot", "name": "OTP Bot", "url": "https://t.me/derox_X_bot"},
        {"id": "@akashdmmxbotlink", "name": "Withdrawal", "url": "https://t.me/akashdmmxbotlink"},
        {"id": "@rk_indian_tech1", "name": "Must Join", "url": "https://t.me/rk_indian_tech1"}
    ]

config = Config()
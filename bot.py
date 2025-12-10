import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)
from telegram.constants import ParseMode
import requests
from datetime import datetime
import pytz
from config import config
from database import db

# Set up logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

IST = pytz.timezone('Asia/Kolkata')

class ReferralBot:
    def __init__(self):
        self.db = db
        self.settings = self.db.get_settings()
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command"""
        user = update.effective_user
        user_id = user.id
        referral_code = context.args[0] if context.args else None
        
        # Check if user exists
        user_data = self.db.get_user(user_id)
        
        if not user_data:
            # New user registration
            user_data = {
                "user_id": user_id,
                "username": user.username,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "start_date": datetime.now(IST),
                "referred_by": referral_code.replace("REF", "") if referral_code and referral_code.startswith("REF") else None
            }
            
            # Check for self-referral
            if user_data["referred_by"] and str(user_id) == user_data["referred_by"]:
                user_data["referred_by"] = None
            
            self.db.create_user(user_data)
            
            # If referred by someone, update referrer's count
            if user_data["referred_by"]:
                referrer_id = int(user_data["referred_by"])
                # Verify referrer exists
                referrer = self.db.get_user(referrer_id)
                if referrer:
                    # Check if new user has joined all channels
                    if await self.check_channels_joined(user_id, context):
                        self.db.increment_referral_count(referrer_id)
                        await context.bot.send_message(
                            chat_id=referrer_id,
                            text=f"🎉 Congratulations! You earned ₹{self.settings['referral_reward']} for successful referral!"
                        )
        
        # Check channel membership
        channels_joined = await self.check_channels_joined(user_id, context)
        
        if not channels_joined:
            await self.show_channel_buttons(update, context)
            return
        
        # Show dashboard
        await self.show_dashboard(update, context, user_data or self.db.get_user(user_id))
    
    async def check_channels_joined(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Check if user has joined all required channels"""
        channels = self.settings["required_channels"]
        
        for channel in channels:
            try:
                chat_member = await context.bot.get_chat_member(
                    chat_id=channel["id"].replace("@", ""),
                    user_id=user_id
                )
                if chat_member.status in ['left', 'kicked', 'banned']:
                    return False
            except Exception as e:
                logger.error(f"Error checking channel membership: {e}")
                return False
        
        # Update user's channel status
        self.db.update_user(user_id, {
            "channels_joined": [channel["id"] for channel in channels],
            "last_active": datetime.now(IST)
        })
        return True
    
    async def show_channel_buttons(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show buttons for required channels"""
        channels = self.settings["required_channels"]
        
        keyboard = []
        for channel in channels:
            keyboard.append([InlineKeyboardButton(
                f"📢 Join {channel['name']}",
                url=channel["url"]
            )])
        
        keyboard.append([InlineKeyboardButton("✅ I've Joined All Channels", callback_data="check_channels")])
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "📋 **Please join all required channels to continue:**\n\n"
            "You must join all channels below to use the bot and earn rewards.",
            reply_markup=reply_markup,
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def check_channels_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Callback for channel check button"""
        query = update.callback_query
        await query.answer()
        
        user_id = query.from_user.id
        
        if await self.check_channels_joined(user_id, context):
            user_data = self.db.get_user(user_id)
            await self.show_dashboard(update, context, user_data)
        else:
            await query.edit_message_text(
                "❌ **You haven't joined all channels yet!**\n\n"
                "Please join all the required channels and try again.",
                parse_mode=ParseMode.MARKDOWN
            )
    
    async def show_dashboard(self, update: Update, context: ContextTypes.DEFAULT_TYPE, user_data: dict):
        """Show user dashboard"""
        user_id = user_data["user_id"]
        referral_link = f"https://t.me/{context.bot.username}?start=REF{user_id}"
        
        # Calculate pending withdrawal amount
        pending_withdrawals = list(db.withdrawals.find({
            "user_id": user_id,
            "status": "pending"
        }))
        pending_amount = sum(w["amount"] for w in pending_withdrawals)
        
        message = (
            f"👤 **Welcome {user_data.get('first_name', 'User')}!**\n\n"
            f"💰 **Wallet Balance:** ₹{user_data['wallet_balance']}\n"
            f"👥 **Total Referrals:** {user_data['successful_referrals']}\n"
            f"📊 **Successful Referrals:** {user_data['successful_referrals']}\n"
            f"⏳ **Pending Withdrawal:** ₹{pending_amount}\n\n"
            f"🔗 **Your Referral Link:**\n`{referral_link}`\n\n"
            f"📝 **Withdrawal Rules:**\n"
            f"• Minimum {self.settings['min_referrals_for_withdrawal']} referrals required\n"
            f"• ₹{self.settings['referral_reward']} per successful referral\n"
            f"• 1 withdrawal per {self.settings['min_referrals_for_withdrawal']} referrals\n"
        )
        
        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data="refresh_dashboard")],
            [InlineKeyboardButton("💸 Request Withdrawal", callback_data="request_withdrawal")],
            [InlineKeyboardButton("📊 Referral Stats", callback_data="referral_stats")],
            [InlineKeyboardButton("📋 Check Channels", callback_data="check_channels")]
        ]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        if update.callback_query:
            await update.callback_query.edit_message_text(
                message,
                reply_markup=reply_markup,
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await update.message.reply_text(
                message,
                reply_markup=reply_markup,
                parse_mode=ParseMode.MARKDOWN
            )
    
    async def request_withdrawal(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle withdrawal request"""
        query = update.callback_query
        await query.answer()
        
        user_id = query.from_user.id
        user_data = self.db.get_user(user_id)
        
        # Check minimum referrals
        if user_data["successful_referrals"] < self.settings["min_referrals_for_withdrawal"]:
            await query.edit_message_text(
                f"❌ **Minimum {self.settings['min_referrals_for_withdrawal']} referrals required for withdrawal!**\n"
                f"You currently have {user_data['successful_referrals']} successful referrals.",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        # Check if user already has pending withdrawal
        pending_withdrawals = list(db.withdrawals.find({
            "user_id": user_id,
            "status": "pending"
        }))
        
        if pending_withdrawals:
            await query.edit_message_text(
                "⏳ **You already have a pending withdrawal request!**\n"
                "Please wait for it to be processed.",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        # Check withdrawal frequency (1 per 5 referrals)
        if user_data["withdrawal_count"] >= user_data["successful_referrals"] // self.settings["min_referrals_for_withdrawal"]:
            await query.edit_message_text(
                "❌ **Withdrawal limit reached!**\n"
                f"You can withdraw once per {self.settings['min_referrals_for_withdrawal']} referrals.",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        amount = user_data["wallet_balance"]
        min_amount = self.settings["referral_reward"] * self.settings["min_referrals_for_withdrawal"]
        
        if amount < min_amount:
            await query.edit_message_text(
                f"❌ **Minimum withdrawal amount is ₹{min_amount}!**\n"
                f"Your current balance: ₹{amount}",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        # Create withdrawal request
        withdrawal_id = self.db.create_withdrawal(user_id, amount)
        
        # Update user balance and withdrawal count
        self.db.update_user(user_id, {
            "wallet_balance": 0,
            "withdrawal_count": user_data["withdrawal_count"] + 1,
            "last_withdrawal_request": datetime.now(IST)
        })
        
        # Notify admin
        admin_id = config.ADMIN_ID
        if admin_id:
            admin_message = (
                f"🔄 **New Withdrawal Request**\n\n"
                f"👤 User: {user_data.get('first_name', 'N/A')} (@{user_data.get('username', 'N/A')})\n"
                f"🆔 ID: `{user_id}`\n"
                f"💰 Amount: ₹{amount}\n"
                f"📅 Date: {datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"🔢 Withdrawal ID: `{withdrawal_id.inserted_id}`"
            )
            
            keyboard = [
                [
                    InlineKeyboardButton("✅ Approve", callback_data=f"approve_{withdrawal_id.inserted_id}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"reject_{withdrawal_id.inserted_id}")
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=admin_message,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                logger.error(f"Failed to notify admin: {e}")
        
        await query.edit_message_text(
            f"✅ **Withdrawal request submitted!**\n\n"
            f"💰 Amount: ₹{amount}\n"
            f"📅 Request ID: `{withdrawal_id.inserted_id}`\n\n"
            "Your request has been sent to admin for approval. "
            "You will be notified once it's processed.",
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def handle_admin_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle admin approval/rejection"""
        query = update.callback_query
        await query.answer()
        
        if not query.data.startswith(("approve_", "reject_")):
            return
        
        admin_id = query.from_user.id
        if admin_id != config.ADMIN_ID:
            await query.answer("You are not authorized!", show_alert=True)
            return
        
        action, withdrawal_id = query.data.split("_", 1)
        status = "approved" if action == "approve" else "rejected"
        
        # Update withdrawal status
        withdrawal = self.db.withdrawals.find_one({"_id": withdrawal_id})
        if not withdrawal:
            await query.answer("Withdrawal not found!", show_alert=True)
            return
        
        self.db.update_withdrawal_status(withdrawal_id, status, admin_id)
        
        # Notify user
        user_id = withdrawal["user_id"]
        user_data = self.db.get_user(user_id)
        
        if status == "approved":
            message = f"✅ **Withdrawal Approved!**\n\n₹{withdrawal['amount']} has been approved for withdrawal."
        else:
            # Refund amount to user's wallet
            self.db.update_user(user_id, {
                "$inc": {"wallet_balance": withdrawal['amount']},
                "$inc": {"withdrawal_count": -1}
            })
            message = f"❌ **Withdrawal Rejected!**\n\n₹{withdrawal['amount']} has been refunded to your wallet."
        
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=message,
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            logger.error(f"Failed to notify user: {e}")
        
        # Update admin message
        await query.edit_message_text(
            f"Withdrawal {status} successfully!\n"
            f"User: {user_data.get('first_name', 'N/A')}\n"
            f"Amount: ₹{withdrawal['amount']}",
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def referral_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show referral statistics"""
        query = update.callback_query
        await query.answer()
        
        user_id = query.from_user.id
        user_data = self.db.get_user(user_id)
        
        # Get top referrers
        top_referrers = self.db.get_top_referrers(10)
        
        message = f"📊 **Referral Leaderboard**\n\n"
        message += f"Your Rank: #{self._get_user_rank(user_id, top_referrers)}\n"
        message += f"Your Referrals: {user_data['successful_referrals']}\n\n"
        
        message += "🏆 **Top Referrers:**\n"
        for i, ref in enumerate(top_referrers[:5], 1):
            name = ref.get('first_name', 'User')
            if ref.get('username'):
                name = f"@{ref['username']}"
            message += f"{i}. {name}: {ref['successful_referrals']} referrals (₹{ref['wallet_balance']})\n"
        
        await query.edit_message_text(
            message,
            parse_mode=ParseMode.MARKDOWN
        )
    
    def _get_user_rank(self, user_id: int, top_referrers: list) -> int:
        """Get user's rank in leaderboard"""
        for i, user in enumerate(top_referrers, 1):
            if user['user_id'] == user_id:
                return i
        return len(top_referrers) + 1
    
    async def admin_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to get bot statistics"""
        user_id = update.effective_user.id
        
        if user_id != config.ADMIN_ID:
            await update.message.reply_text("❌ Unauthorized!")
            return
        
        total_users = self.db.get_user_count()
        total_withdrawals = self.db.withdrawals.count_documents({})
        pending_withdrawals = self.db.withdrawals.count_documents({"status": "pending"})
        today_stats = self.db.get_today_referrals()
        
        message = (
            f"📊 **Bot Statistics**\n\n"
            f"👥 Total Users: {total_users}\n"
            f"💰 Total Withdrawals: {total_withdrawals}\n"
            f"⏳ Pending Withdrawals: {pending_withdrawals}\n"
            f"📈 Today's Referrals: {today_stats['count']}\n"
            f"💵 Today's Amount: ₹{today_stats['total_amount']}\n\n"
            f"⚙️ Current Settings:\n"
            f"• Referral Reward: ₹{self.settings['referral_reward']}\n"
            f"• Min Referrals for Withdrawal: {self.settings['min_referrals_for_withdrawal']}\n"
            f"• Required Channels: {len(self.settings['required_channels'])}"
        )
        
        await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)
    
    async def broadcast(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin broadcast message to all users"""
        user_id = update.effective_user.id
        
        if user_id != config.ADMIN_ID:
            await update.message.reply_text("❌ Unauthorized!")
            return
        
        if not context.args:
            await update.message.reply_text("Usage: /broadcast <message>")
            return
        
        message = " ".join(context.args)
        all_users = self.db.get_all_users()
        
        success = 0
        failed = 0
        
        await update.message.reply_text(f"📢 Broadcasting to {len(all_users)} users...")
        
        for user in all_users:
            try:
                await context.bot.send_message(
                    chat_id=user['user_id'],
                    text=f"📢 **Announcement from Admin:**\n\n{message}",
                    parse_mode=ParseMode.MARKDOWN
                )
                success += 1
            except Exception as e:
                logger.error(f"Failed to send to {user['user_id']}: {e}")
                failed += 1
        
        await update.message.reply_text(
            f"✅ Broadcast completed!\n"
            f"✅ Successful: {success}\n"
            f"❌ Failed: {failed}"
        )

def main():
    """Start the bot"""
    bot = ReferralBot()
    
    # Create application
    application = Application.builder().token(config.BOT_TOKEN).build()
    
    # Add handlers
    application.add_handler(CommandHandler("start", bot.start))
    application.add_handler(CommandHandler("stats", bot.admin_stats))
    application.add_handler(CommandHandler("broadcast", bot.broadcast))
    
    application.add_handler(CallbackQueryHandler(bot.check_channels_callback, pattern="^check_channels$"))
    application.add_handler(CallbackQueryHandler(bot.request_withdrawal, pattern="^request_withdrawal$"))
    application.add_handler(CallbackQueryHandler(bot.referral_stats, pattern="^referral_stats$"))
    application.add_handler(CallbackQueryHandler(bot.show_dashboard, pattern="^refresh_dashboard$"))
    application.add_handler(CallbackQueryHandler(bot.handle_admin_callback, pattern="^(approve|reject)_"))
    
    # Start bot
    print("🤖 Bot is starting...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
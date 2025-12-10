# Clone the repository
git clone https://github.com/yourusername/telegram-referral-bot.git
cd telegram-referral-bot

# Install dependencies
pip install -r requirements.txt

# Set up environment variables
cp .env.example .env
# Edit .env with your actual values

# Run the bot locally
python bot.py

# In another terminal, run admin panel
python admin_panel.py

# Access admin panel at http://localhost:5000/admin
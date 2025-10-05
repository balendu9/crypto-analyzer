from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
from telegram import InlineKeyboardButton, InlineKeyboardMarkup 

import requests
import json
import re 
from datetime import datetime, timedelta
import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()


BINANCE_API_URL = "https://api.binance.com/api/v3/klines"
NEWS_API_KEY = os.getenv("NEWS_API")   # better than os.environ.get
NEWS_API_URL = "https://newsapi.org/v2/everything"

TELEGRAM_API = os.getenv("TELEGRAM_BOT_API")

# ✅ Configure Gemini with API key from .env
genai.configure(api_key=os.getenv("GEMINI_API_KEY_1"))
model1 = genai.GenerativeModel("gemini-2.5-flash")


genai.configure(api_key=os.getenv("GEMINI_API_KEY_2"))
model2 = genai.GenerativeModel("gemini-2.5-flash")



genai.configure(api_key=os.getenv("GEMINI_API_KEY_3"))
model3 = genai.GenerativeModel("gemini-2.5-flash")

trading_pairs = [
    "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "ADAUSDT",
    "XRPUSDT", "DOTUSDT", "DOGEUSDT", "LTCUSDT", "MATICUSDT"
]
# /start command handler
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    intro_text = (
        "🚀 *Welcome to Aset!* 🚀\n\n"
        "💹 Get on-demand real-time updates for your favorite trading pairs.\n"
        "Just click one of the buttons below to get started! or write whatever pair you want result for."
    )

    keyboard = [] 
    for i in range(0, len(trading_pairs), 5):
        row = [
            InlineKeyboardButton(pair, callback_data=pair)
            for pair in trading_pairs[i:i+5]
        ]
        keyboard.append(row)
    
    reply_markup = InlineKeyboardMarkup(keyboard)
        
    await update.message.reply_text(intro_text, reply_markup=reply_markup, parse_mode="Markdown")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()  # stops the loading animation

    chat_id = query.message.chat.id  # <--- fixed
    symbol = query.data.replace("USDT", "")
    
    await handle_symbol(chat_id, context, symbol)


def fetch_candles(symbol: str, interval="15m", limit=24):
    params = {
        "symbol": symbol,
        "interval": interval,
        "limit": limit
    }

    response = requests.get(BINANCE_API_URL, params=params)
    if response.status_code == 200:
        return response.json()
    else:
        return None


def fetch_news(ticker: str):
    two_days_ago = (datetime.utcnow() - timedelta(days=2)).strftime("%Y-%m-%d")

    query = "Crypto OR Bitcoin OR Coindesk OR {ticker}"

    params = {
        "q": query,
        "from": two_days_ago,
        "sortBy": "popularity",
        "language": "en",
        "pageSize": 20,
        "apiKey": NEWS_API_KEY
    }

    response = requests.get(NEWS_API_URL, params=params)
    filtered_articles = []
    if response.status_code == 200:
        articles = response.json().get("articles", [])
        for article in articles:
            filtered_articles.append({
                "title": article.get("title"),
                "description": article.get("description"),
            })
        return [{"filteredArticles": filtered_articles}]
    else:
        return []


with open("prompt.json", "r") as f:
    prompt_config = json.load(f)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    symbol = update.message.text.strip().upper()
    await handle_symbol(update.effective_chat.id, context, symbol)

# Handle user messages
async def handle_symbol(chat_id: int, context: ContextTypes.DEFAULT_TYPE, symbol: str):
     # text = update.message.text.lower().strip()

    token = symbol.upper() + "USDT"
    await context.bot.send_message(chat_id=chat_id, text=f"Fetching data for {token}...")

    # Fetch Binance candles
    intervals = ["15m", "1h", "1d"]
    all_candles = []
    for interval in intervals:
        candles = fetch_candles(token, interval)
        if candles:
            for candle in candles:
                all_candles.append({"timeframe": interval, "candles": candle})
    
    output_json = {"allCandles": all_candles}
    await context.bot.send_message(chat_id=chat_id, text="Candles fetched.")    

    prompt_for_candles = f"""

You are a highly intelligent financial analysis engine designed to process cryptocurrency market data and provide actionable insights.

Input:
You will receive structured JSON data containing historical candlestick (OHLCV) data for a specific cryptocurrency trading pair. The data is organized as follows:

{
  "allCandles": [
    {
      "timeframe": "15m",
      "candles": {
        "timestamp": "<ISO8601 timestamp>",
        "open": <float>,
        "high": <float>,
        "low": <float>,
        "close": <float>,
        "volume": <float>
      }
    },
    {
      "timeframe": "1h",
      "candles": { ... }
    },
    {
      "timeframe": "1d",
      "candles": { ... }
    }
  ]
}

Task:
1. Analyze the candlestick data across the different timeframes provided.
2. Identify trends, patterns, and anomalies such as support/resistance levels, price breakouts, reversals, and volume spikes.
3. Assess market strength or weakness based on price movements and volume activity.
4. Generate a structured, concise summary with:
   - Key technical indicators observed
   - Possible price directions and momentum
   - Risk levels or unusual activity worth attention
   - Any patterns that suggest potential trading opportunities

Output format:
Provide the result in JSON format structured as follows:

{
  "summary": "<text>",
  "trends": ["<list of trends>"],
  "key_indicators": ["<list of indicators>"],
  "alerts": ["<list of anomalies or risks>"],
  "confidence": "<low/medium/high>"
}

Notes:
- Use clear and precise language.
- Prioritize accuracy over speculation.
- Base your analysis strictly on the data provided without assuming external factors.
- Prepare the output so that it can later be integrated with sentiment analysis for a comprehensive evaluation.

Now, analyze the provided data and return the JSON output.
Data: {output_json}

    """
    
    response_for_candles = model1.generate_content(prompt_for_candles)
   
    # Fetch crypto news
    crypto_news = fetch_news(token)
    base_prompt = prompt_config["sentiment_prompt"]
    final_prompt = f"{base_prompt}\n{json.dumps(crypto_news, indent=2)}"
    response = model2.generate_content(final_prompt)

    raw_text = response.candidates[0].content.parts[0].text
    json_str = re.sub(r"```json|```", "", raw_text).strip()
    sentiment_data = json.loads(json_str)

    final_data = [output_json, sentiment_data]
    await context.bot.send_message(chat_id=chat_id, text="Processing sentiment data...")

    # Final analysis
    now = datetime.now().strftime("%m/%d/%Y at %I:%M%p")

    analysis_prompt = f"""
Here is market data for {token}:
{json.dumps(final_data, indent=2)}

Each JSON element is a candlestick:
- timeframe: "15m", "1h", "1d"
- candles: [openTime, open, high, low, close, volume, closeTime, quoteVolume, trades, takerBuyBaseVolume, takerBuyQuoteVolume, ignore]

At the end, short-term and long-term sentiment from crypto news (past 7 days) is included.

---

### Group Data
- Short-term: 15m
- Medium-term: 1h
- Long-term: 1d

---

### Analyze Data

**Short-term (15m + 1h):**
- Assess volatility, support/resistance, key zones, trendlines, divergences.
- Combine lagging indicators (MACD, RSI, OBV) with price action.

**Long-term (1d + 1h):**
- Evaluate overall trend, major support/resistance, trendlines, divergences.
- Detect structural shifts and long-term opportunities.

---

### Generate Trading Recommendations

**Spot Trading:**
- Action: buy/sell/hold
- Entry, Stop-Loss, Take Profit
- Rationale:
    - **Primary Signals:** Price action, support/resistance, trendlines, divergences
    - **Lagging Indicators:** MACD, RSI, OBV confirmation
    - **Sentiment Analysis:** Volume trends, news sentiment, macro factors

**Leveraged Trading:**
- Position: long/short
- Recommended Leverage
- Entry, Stop-Loss, Take Profit
- Rationale:
    - **Primary Signals:** Price action, support/resistance, divergences
    - **Lagging Indicators:** Indicator confirmation
    - **Sentiment & Macro:** Volume, sentiment, macro factors

---

### Output
- Format for Telegram (HTML)
- Bold headers for sections, line breaks, bullets
- Include current date & time: "mm/dd/yyyy at hh:mmpm"

---

### 5. Output Template

**{token} analysis for {now}**

**Spot Recommendations:**

**Short-term:**
- Action: ...
- Entry Price: ...
- Stop Loss: ...
- Take Profit: ...
- Rationale:
    - **Primary Signals:** ...
    - **Lagging Indicators:** ...
    - **Sentiment Analysis:** ...

**Long-term:**
- Action: ...
- Entry Price: ...
- Stop Loss: ...
- Take Profit: ...
- Rationale:
    - **Primary Signals:** ...
    - **Lagging Indicators:** ...
    - **Sentiment Analysis:** ...

**Leveraged Recommendations:**

**Short-term:**
- Action: ...
- Entry Price: ...
- Stop Loss: ...
- Take Profit: ...
- Rationale:
    - **Primary Signals:** ...
    - **Lagging Indicators:** ...
    - **Sentiment Analysis:** ...

**Long-term:**
- Action: ...
- Entry Price: ...
- Stop Loss: ...
- Take Profit: ...
- Rationale:
    - **Primary Signals:** ...
    - **Lagging Indicators:** ...
    - **Sentiment Analysis:** ...
"""
    trade_response = model3.generate_content(analysis_prompt)
    final_text = trade_response.text

    chunks = split_text(final_text)
    for chunk in chunks:
        await context.bot.send_message(chat_id=chat_id, text=chunk, parse_mode="HTML")




def split_text(text, chunk_size=4000):
    chunks = []
    while len(text) > chunk_size:
        split_index = text.rfind("\n", 0, chunk_size)
        if split_index == -1:
            split_index = chunk_size
        chunks.append(text[:split_index])
        text = text[split_index:].lstrip()
    chunks.append(text)
    return chunks



# Main function
def main():
    # Replace with your Bot Token from @BotFather
    TOKEN = TELEGRAM_API

    app = Application.builder().token(TOKEN).build()

    # Add handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(button_callback))  # Important: handle buttons

    # Run the bot
    app.run_polling()

if __name__ == "__main__":
    main()

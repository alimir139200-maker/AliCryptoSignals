import os
import requests
import sqlite3

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

API = "https://api1.tabdeal.org/r/api/v1"

def send_message(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    requests.post(url, json={
        "chat_id": CHAT_ID,
        "text": text
    }, timeout=20).raise_for_status()

def ema(values, period):
    alpha = 2 / (period + 1)
    result = values[0]
    for value in values[1:]:
        result = value * alpha + result * (1 - alpha)
    return result

def rsi(values, period=14):
    changes = [
        values[i] - values[i-1]
        for i in range(1, len(values))
    ]
    gains = [max(x, 0) for x in changes[-period:]]
    losses = [max(-x, 0) for x in changes[-period:]]

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    if avg_loss == 0:
        return 100

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

def scan(symbol):
    response = requests.get(
        API + "/klines",
        params={
            "symbol": symbol,
            "interval": "30m",
            "limit": 100
        },
        timeout=20
    )
    response.raise_for_status()
    data = response.json()

    if isinstance(data, dict):
        data = data.get("data") or data.get("result")

    if not isinstance(data, list) or len(data) < 30:
        raise ValueError("داده بازار معتبر نیست")

    closes = [float(row[4]) for row in data]

    fast = ema(closes[-60:], 9)
    slow = ema(closes[-60:], 21)
    strength = rsi(closes)

    if fast > slow and strength >= 50:
        return "خرید", closes[-1], strength

    if fast < slow and strength <= 50:
        return "فروش", closes[-1], strength

    return "انتظار", closes[-1], strength

def main():
    if not TOKEN or not CHAT_ID:
        raise ValueError("تنظیمات تلگرام ناقص است")

    with sqlite3.connect("signals.db") as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                symbol TEXT PRIMARY KEY,
                signal TEXT
            )
        """)

        for symbol in ["BTC_IRT", "ETH_IRT"]:
            signal, price, strength = scan(symbol)

            old = db.execute(
                "SELECT signal FROM signals WHERE symbol=?",
                (symbol,)
            ).fetchone()

            db.execute(
                "INSERT OR REPLACE INTO signals VALUES (?, ?)",
                (symbol, signal)
            )
            db.commit()

            if signal != "انتظار" and (
                old is None or old[0] != signal
            ):
                send_message(
                    f"🔔 سیگنال آزمایشی {signal}\n"
                    f"بازار: {symbol}\n"
                    f"قیمت: {price:,.0f}\n"
                    f"RSI: {strength:.1f}\n\n"
                    "این هشدار تضمین سود نیست."
                )

if __name__ == "__main__":
    main()

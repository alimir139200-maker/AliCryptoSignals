
import os
import sqlite3
import requests

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

API = "https://api1.tabdeal.org/r/api/v1"
INTERVAL = 30 * 60 * 1000


def send_message(message):
    response = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": message},
        timeout=20,
    )
    response.raise_for_status()
    if not response.json().get("ok"):
        raise RuntimeError("ارسال پیام تلگرام ناموفق بود")


def ema(values, period):
    result = sum(values[:period]) / period
    alpha = 2 / (period + 1)
    for value in values[period:]:
        result = value * alpha + result * (1 - alpha)
    return result


def rsi(values, period=14):
    changes = [values[i] - values[i-1] for i in range(1, len(values))]
    recent = changes[-period:]
    gains = [max(x, 0) for x in recent]
    losses = [max(-x, 0) for x in recent]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def get_trades(symbol):
    response = requests.get(
        API + "/trades",
        params={"tabdealSymbol": symbol, "limit": 2000},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()

    if isinstance(data, dict):
        data = data.get("data") or data.get("result") or []

    if not isinstance(data, list):
        raise ValueError("پاسخ معاملات قابل شناسایی نیست")

    trades = []
    for item in data:
        try:
            trades.append((
                int(item["id"]),
                int(item["time"]),
                float(item["price"]),
            ))
        except (KeyError, TypeError, ValueError):
            continue

    return trades


def scan(db, symbol):
    trades = get_trades(symbol)

    db.executemany(
        "INSERT OR IGNORE INTO trades VALUES (?, ?, ?, ?)",
        [(symbol, tid, stamp, price)
         for tid, stamp, price in trades],
    )
    db.commit()

    rows = db.execute(
        """SELECT timestamp, price FROM trades
           WHERE symbol=? ORDER BY timestamp, trade_id""",
        (symbol,),
    ).fetchall()

    candles = {}
    for timestamp, price in rows:
        bucket = timestamp // INTERVAL
        if bucket not in candles:
            candles[bucket] = [price, price, price, price]
        else:
            candles[bucket][1] = max(candles[bucket][1], price)
            candles[bucket][2] = min(candles[bucket][2], price)
            candles[bucket][3] = price

    closes = [candles[k][3] for k in sorted(candles)]

    if len(closes) < 30:
        print(f"{symbol}: هنوز فقط {len(closes)} کندل جمع شده است.")
        return None

    fast = ema(closes[-60:], 9)
    slow = ema(closes[-60:], 21)
    strength = rsi(closes, 14)

    if fast > slow and strength >= 50:
        signal = "خرید"
    elif fast < slow and strength <= 50:
        signal = "فروش"
    else:
        signal = "انتظار"

    return signal, closes[-1], strength


def main():
    if not TOKEN or not CHAT_ID:
        raise ValueError("تنظیمات تلگرام ناقص است")

    with sqlite3.connect("signals.db") as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                symbol TEXT,
                trade_id INTEGER,
                timestamp INTEGER,
                price REAL,
                PRIMARY KEY (symbol, trade_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                symbol TEXT PRIMARY KEY,
                signal TEXT
            )
        """)

        for symbol in ["BTC_IRT", "ETH_IRT"]:
            result = scan(db, symbol)
            if result is None:
                continue

            signal, price, strength = result
            old = db.execute(
                "SELECT signal FROM signals WHERE symbol=?",
                (symbol,),
            ).fetchone()

            db.execute(
                "INSERT OR REPLACE INTO signals VALUES (?, ?)",
                (symbol, signal),
            )
            db.commit()

            if signal != "انتظار" and (
                old is None or old[0] != signal
            ):
                send_message(
                    f"🔔 سیگنال {signal}\n"
                    f"بازار: {symbol}\n"
                    f"قیمت: {price:,.0f}\n"
                    f"RSI: {strength:.1f}\n"
                    "این هشدار تضمین سود نیست."
                )


if __name__ == "__main__":
    main()

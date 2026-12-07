"""PHORO-TECHNOLOGIES — Futures Testnet Bot
SHORT only | Auto DCA | TP1/TP2/SL | Binance Futures Testnet
Hardwork pays
"""
import os
import time
import ccxt

APP_NAME = "PHORO-TECHNOLOGIES"
SYMBOL = "BTC/USDT"
TIMEFRAME = "5m"
POLL_SECONDS = 30

# Testnet Keys from Render Environment
API_KEY = os.getenv("BINANCE_API_KEY", "")
API_SECRET = os.getenv("BINANCE_API_SECRET", "")

# Your Rules
MAX_OPEN_POSITIONS = 4
ALLOCATION = 0.15  # 15% per trade
MAX_LEVERAGE = 3
MAX_SIGNAL_TIMEFRAME_MINUTES = 59
MAX_SIGNAL_MOVE_PERCENT = 3.0
DCA_ADD_PERCENT = 0.25  # Add 25% on DCA

# Crypto Flow - optional
CRYPTO_FLOW_API_URL = os.getenv("CRYPTO_FLOW_API_URL", "").strip()
CRYPTO_FLOW_API_KEY = os.getenv("CRYPTO_FLOW_API_KEY", "").strip()

class PhoroBot:
    def __init__(self):
        # BINANCE FUTURES TESTNET
        self.exchange = ccxt.binance({
            "apiKey": API_KEY,
            "secret": API_SECRET,
            "enableRateLimit": True,
            "options": {"defaultType": "future"},
        })
        self.exchange.set_sandbox_mode(True)  # TESTNET ONLY
        self.exchange.load_markets()
        self.seen_ids = set()
        print(f"{APP_NAME} - Hardwork pays")
        print("MODE: BINANCE FUTURES TESTNET | NO REAL MONEY")

    def get_balance(self):
        bal = self.exchange.fetch_balance()
        return float(bal.get("USDT", {}).get("free", 0))

    def get_price(self):
        return float(self.exchange.fetch_ticker(SYMBOL)["last"])

    def get_open_positions(self):
        positions = self.exchange.fetch_positions([SYMBOL])
        return [p for p in positions if float(p.get("contracts", 0)) > 0]

    def get_ohlcv(self):
        return self.exchange.fetch_ohlcv(SYMBOL, timeframe=TIMEFRAME, limit=100)

    def ema(self, values, period):
        alpha = 2 / (period + 1)
        out = [values[0]]
        for v in values[1:]:
            out.append(alpha * v + (1 - alpha) * out[-1])
        return out

    def rsi(self, values, period=14):
        gains, losses = [], []
        for i in range(1, len(values)):
            ch = values[i] - values[i-1]
            gains.append(max(ch, 0))
            losses.append(max(-ch, 0))
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period
        out = [50.0]*period
        for i in range(period, len(gains)):
            avg_gain = (avg_gain*(period-1)+gains[i])/period
            avg_loss = (avg_loss*(period-1)+losses[i])/period
            rs = avg_gain/avg_loss if avg_loss else 999
            out.append(100 - (100/(1+rs)))
        return out

    def scanner_signal(self):
        try:
            candles = self.get_ohlcv()
            closes = [float(c[4]) for c in candles]
            highs = [float(c[2]) for c in candles]
            lows = [float(c[3]) for c in candles]
            fast = self.ema(closes, 9)
            slow = self.ema(closes, 21)
            rsi_v = self.rsi(closes, 14)
            # ATR
            trs = []
            for i in range(1, len(candles)):
                trs.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
            atr = sum(trs[-14:])/14
            price = closes[-1]
            crossed = rsi_v[-2] >= 55 and rsi_v[-1] < 55
            downtrend = fast[-1] < slow[-1]
            if not (crossed and downtrend):
                return None
            entry = price
            tp1 = entry - 1.0*atr
            tp2 = entry - 1.8*atr
            sl = entry + 1.2*atr
            dca = entry + 0.5*atr
            return {"id": f"scanner-{candles[-1][0]}", "entry": entry,
                    "take_profit_1": tp1, "take_profit_2": tp2,
                    "stop_loss": sl, "dca_entry": dca,
                    "timeframe_minutes": 5, "move_percent": abs(entry-tp2)/entry*100,
                    "leverage": 1}
        except Exception as e:
            print(f"[Scanner] {e}")
            return None

    def validate(self, s):
        if not (0 < s["take_profit_2"] < s["take_profit_1"] < s["entry"] < s["stop_loss"]):
            return False
        if s["move_percent"] >= MAX_SIGNAL_MOVE_PERCENT:
            return False
        if s["timeframe_minutes"] >= 60:
            return False
        return True

    def open_short(self, signal):
        if signal["id"] in self.seen_ids:
            return
        if len(self.get_open_positions()) >= MAX_OPEN_POSITIONS:
            print("[SKIP] 4 positions max")
            return
        if not self.validate(signal):
            print("[SKIP] Invalid signal levels")
            return
        self.seen_ids.add(signal["id"])
        balance = self.get_balance()
        margin = balance * ALLOCATION
        lev = min(int(signal["leverage"]), MAX_LEVERAGE)
        entry = float(signal["entry"])
        qty = (margin * lev) / entry
        # Set leverage
        try:
            self.exchange.set_leverage(lev, SYMBOL)
        except Exception as e:
            print(f"Leverage: {e}")
        # 1. OPEN SHORT MARKET ORDER - AUTO FILL ON TESTNET
        order = self.exchange.create_market_sell_order(SYMBOL, qty)
        print(f"\n[OPEN SHORT] entry~{entry:.2f} qty={qty:.6f} margin={margin:.2f} lev={lev}x")
        # 2. TP1 - Sell 50% (BUY to close short)
        tp1_qty = qty / 2
        try:
            self.exchange.create_limit_buy_order(SYMBOL, tp1_qty, signal["take_profit_1"])
            print(f"[TP1 SET] {signal['take_profit_1']:.2f} qty={tp1_qty:.6f}")
        except Exception as e:
            print(f"TP1 error: {e}")
        # 3. TP2 - Close rest
        try:
            self.exchange.create_limit_buy_order(SYMBOL, qty - tp1_qty, signal["take_profit_2"])
            print(f"[TP2 SET] {signal['take_profit_2']:.2f}")
        except Exception as e:
            print(f"TP2 error: {e}")
        # 4. STOP LOSS - Close all
        try:
            self.exchange.create_order(SYMBOL, "STOP_MARKET", "buy", qty, None, {"stopPrice": signal["stop_loss"], "closePosition": True})
            print(f"[SL SET] {signal['stop_loss']:.2f}")
        except Exception as e:
            print(f"SL error: {e}")
        # 5. DCA ORDER - If price goes UP to DCA, add 25%
        dca_qty = qty * DCA_ADD_PERCENT
        try:
            self.exchange.create_limit_sell_order(SYMBOL, dca_qty, signal["dca_entry"])
            print(f"[DCA SET] {signal['dca_entry']:.2f} add qty={dca_qty:.6f}")
        except Exception as e:
            print(f"DCA error: {e}")

    def run(self):
        print("="*60)
        print("Bot Started - Waiting for SHORT signals...")
        print("="*60)
        while True:
            try:
                sig = self.scanner_signal()
                if sig:
                    print(f"[SIGNAL] SHORT entry={sig['entry']:.2f} TP1={sig['take_profit_1']:.2f} TP2={sig['take_profit_2']:.2f} SL={sig['stop_loss']:.2f} DCA={sig['dca_entry']:.2f}")
                    self.open_short(sig)
                bal = self.get_balance()
                pos = self.get_open_positions()
                print(f"\rBalance: {bal:.2f} USDT | Open: {len(pos)}/{MAX_OPEN_POSITIONS}", end="", flush=True)
            except Exception as e:
                print(f"\n[Loop Error] {e}")
            time.sleep(POLL_SECONDS)

if __name__ == "__main__":
    if not API_KEY or not API_SECRET:
        print("ERROR: Set BINANCE_API_KEY and BINANCE_API_SECRET in Render Environment")
    else:
        bot = PhoroBot()
        bot.run()

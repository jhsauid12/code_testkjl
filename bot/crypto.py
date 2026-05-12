"""
Cryptocurrency module for Montana Economy Bot (ECONOV V3)
Система криптовалют с влиянием игроков

Поддерживаемые криптовалюты:
- Bitcoin (BTC)
- Ethereum (ETH) 
- Tether (USDT)

Файл: bot/crypto.py
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message, ReplyParameters

from bot.services import EconomyService, ServiceError
from bot.utils import format_money, format_error_message, format_success_message, parse_positive_int

# ─────────────────────────────────────────────
#  Константы криптовалют
# ─────────────────────────────────────────────

SUPPORTED_CRYPTOS = {
    "BTC": {
        "name": "Bitcoin",
        "symbol": "₿",
        "emoji": "🟠",
        "initial_price": 45000,
        "volatility": 0.05,  # 5% волатильность
        "min_transaction": 0.00000001,  # 1 сатоши
        "precision": 8,
    },
    "ETH": {
        "name": "Ethereum", 
        "symbol": "Ξ",
        "emoji": "🔷",
        "initial_price": 3000,
        "volatility": 0.08,  # 8% волатильность
        "min_transaction": 0.000001,
        "precision": 6,
    },
    "USDT": {
        "name": "Tether",
        "symbol": "₮",
        "emoji": "🟢", 
        "initial_price": 1,
        "volatility": 0.01,  # 1% волатильность (стабильный)
        "min_transaction": 1,
        "precision": 2,
    }
}

# ─────────────────────────────────────────────
#  Схема базы данных для криптовалют
# ─────────────────────────────────────────────

CRYPTO_SCHEMA = """
-- Балансы криптовалют пользователей
CREATE TABLE IF NOT EXISTS crypto_balances (
    user_id INTEGER NOT NULL,
    crypto_symbol TEXT NOT NULL,
    balance REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, crypto_symbol),
    FOREIGN KEY (user_id) REFERENCES users(telegram_id) ON DELETE CASCADE
);

-- Рыночные данные криптовалют
CREATE TABLE IF NOT EXISTS crypto_market (
    crypto_symbol TEXT PRIMARY KEY,
    price_usd REAL NOT NULL,
    market_cap REAL NOT NULL DEFAULT 0,
    total_supply REAL NOT NULL DEFAULT 0,
    circulating_supply REAL NOT NULL DEFAULT 0,
    volume_24h REAL NOT NULL DEFAULT 0,
    price_change_24h REAL NOT NULL DEFAULT 0,
    last_updated TEXT NOT NULL
);

-- История транзакций криптовалют
CREATE TABLE IF NOT EXISTS crypto_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    crypto_symbol TEXT NOT NULL,
    transaction_type TEXT NOT NULL, -- 'buy', 'sell', 'transfer'
    amount REAL NOT NULL,
    price_usd REAL NOT NULL,
    total_usd REAL NOT NULL,
    counterpart_id INTEGER, -- для переводов
    description TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(telegram_id) ON DELETE CASCADE,
    FOREIGN KEY (counterpart_id) REFERENCES users(telegram_id) ON DELETE SET NULL
);

-- Ордера на покупку/продажу
CREATE TABLE IF NOT EXISTS crypto_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    crypto_symbol TEXT NOT NULL,
    order_type TEXT NOT NULL, -- 'buy', 'sell'
    amount REAL NOT NULL,
    price_usd REAL NOT NULL,
    total_usd REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'active', -- 'active', 'filled', 'cancelled'
    filled_amount REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    filled_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(telegram_id) ON DELETE CASCADE
);
"""

# ─────────────────────────────────────────────
#  Вспомогательные функции
# ─────────────────────────────────────────────

def format_crypto_amount(amount: float, crypto_symbol: str) -> str:
    """Форматирует количество криптовалюты с правильной точностью"""
    precision = SUPPORTED_CRYPTOS[crypto_symbol]["precision"]
    return f"{amount:.{precision}f}"

def get_crypto_display_info(crypto_symbol: str) -> dict[str, str]:
    """Получает информацию для отображения криптовалюты"""
    crypto = SUPPORTED_CRYPTOS[crypto_symbol]
    return {
        "name": crypto["name"],
        "symbol": crypto["symbol"], 
        "emoji": crypto["emoji"],
    }

def calculate_market_price(crypto_symbol: str, current_price: float, market_pressure: float = 0) -> float:
    """
    Рассчитывает новую цену на основе рыночного давления
    market_pressure: -1.0 до 1.0 (отрицательное = давление вниз, положительное = вверх)
    """
    crypto = SUPPORTED_CRYPTOS[crypto_symbol]
    volatility = crypto["volatility"]
    
    # Базовое изменение из-за волатильности
    base_change = random.uniform(-volatility, volatility)
    
    # Добавляем рыночное давление
    total_change = base_change + (market_pressure * volatility * 0.5)
    
    # Ограничиваем изменение до ±20% за один раз
    total_change = max(-0.2, min(0.2, total_change))
    
    new_price = current_price * (1 + total_change)
    return max(0.01, new_price)  # Минимальная цена 0.01 USD

# ─────────────────────────────────────────────
#  Основной класс криптовалютной системы
# ─────────────────────────────────────────────

class CryptoService:
    def __init__(self, services: EconomyService):
        self.services = services
        self._cache = {}
    
    async def initialize_crypto_market(self) -> None:
        """Инициализирует рынок криптовалют при первом запуске"""
        async with self.services.db.transaction() as conn:
            for symbol, crypto_data in SUPPORTED_CRYPTOS.items():
                # Проверяем, существует ли запись
                cursor = await conn.execute(
                    "SELECT crypto_symbol FROM crypto_market WHERE crypto_symbol = ?",
                    (symbol,)
                )
                existing = await cursor.fetchone()
                
                if not existing:
                    now = self.services.now_iso()
                    await conn.execute(
                        """
                        INSERT INTO crypto_market (
                            crypto_symbol, price_usd, market_cap, total_supply,
                            circulating_supply, volume_24h, price_change_24h, last_updated
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            symbol,
                            crypto_data["initial_price"],
                            1000000,  # Начальная капитализация
                            21000000 if symbol == "BTC" else (120000000 if symbol == "ETH" else 50000000),
                            19000000 if symbol == "BTC" else (110000000 if symbol == "ETH" else 45000000),
                            100000,  # Начальный объем
                            0,
                            now
                        )
                    )
    
    async def get_crypto_balance(self, user_id: int, crypto_symbol: str) -> float:
        """Получает баланс криптовалюты пользователя"""
        row = await self.services.db.fetchval(
            "SELECT balance FROM crypto_balances WHERE user_id = ? AND crypto_symbol = ?",
            (user_id, crypto_symbol)
        )
        return float(row) if row is not None else 0.0
    
    async def get_crypto_price(self, crypto_symbol: str) -> float:
        """Получает текущую цену криптовалюты"""
        if crypto_symbol not in SUPPORTED_CRYPTOS:
            raise ServiceError("Неподдерживаемая криптовалюта")
            
        price = await self.services.db.fetchval(
            "SELECT price_usd FROM crypto_market WHERE crypto_symbol = ?",
            (crypto_symbol,)
        )
        return float(price) if price is not None else SUPPORTED_CRYPTOS[crypto_symbol]["initial_price"]
    
    async def get_market_overview(self) -> list[dict[str, Any]]:
        """Получает обзор рынка всех криптовалют"""
        rows = await self.services.db.fetchall(
            """
            SELECT crypto_symbol, price_usd, market_cap, volume_24h, price_change_24h, last_updated
            FROM crypto_market
            ORDER BY market_cap DESC
            """
        )
        
        overview = []
        for row in rows:
            symbol = row["crypto_symbol"]
            crypto_info = get_crypto_display_info(symbol)
            overview.append({
                "symbol": symbol,
                "name": crypto_info["name"],
                "emoji": crypto_info["emoji"],
                "price_usd": float(row["price_usd"]),
                "market_cap": float(row["market_cap"]),
                "volume_24h": float(row["volume_24h"]),
                "price_change_24h": float(row["price_change_24h"]),
                "last_updated": row["last_updated"]
            })
        
        return overview
    
    async def buy_crypto(self, user_id: int, crypto_symbol: str, usd_amount: int) -> dict[str, Any]:
        """Покупает криптовалюту за USD"""
        if usd_amount < 1:
            raise ServiceError("Минимальная сумма покупки: 1 USD")
        
        if crypto_symbol not in SUPPORTED_CRYPTOS:
            raise ServiceError("Неподдерживаемая криптовалюта")
        
        async with self.services._write_lock:
            async with self.services.db.transaction() as conn:
                # Проверяем баланс USD
                user_balance = await self.services._fetchone(
                    conn, "SELECT usd_balance FROM users WHERE telegram_id = ?", (user_id,)
                )
                if not user_balance or int(user_balance["usd_balance"]) < usd_amount:
                    raise ServiceError("Недостаточно средств на балансе USD")
                
                # Получаем текущую цену
                current_price = await self.get_crypto_price(crypto_symbol)
                crypto_amount = usd_amount / current_price
                
                # Проверяем минимальную транзакцию
                min_tx = SUPPORTED_CRYPTOS[crypto_symbol]["min_transaction"]
                if crypto_amount < min_tx:
                    raise ServiceError(f"Минимальная сумма для {crypto_symbol}: {format_crypto_amount(min_tx, crypto_symbol)}")
                
                # Списываем USD
                await self.services._change_balance_conn(conn, user_id, "usd", -usd_amount)
                
                # Начисляем криптовалюту
                await conn.execute(
                    """
                    INSERT INTO crypto_balances (user_id, crypto_symbol, balance, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, crypto_symbol) DO UPDATE SET
                        balance = balance + ?,
                        updated_at = ?
                    """,
                    (user_id, crypto_symbol, crypto_amount, self.services.now_iso(), self.services.now_iso(),
                     crypto_amount, self.services.now_iso())
                )
                
                # Записываем транзакцию
                await conn.execute(
                    """
                    INSERT INTO crypto_transactions (
                        user_id, crypto_symbol, transaction_type, amount, price_usd, total_usd, description, created_at
                    ) VALUES (?, ?, 'buy', ?, ?, ?, ?, ?)
                    """,
                    (user_id, crypto_symbol, crypto_amount, current_price, usd_amount, 
                     f"Покупка {crypto_symbol}", self.services.now_iso())
                )
                
                # Обновляем рыночные данные
                await self._update_market_after_buy(conn, crypto_symbol, usd_amount, crypto_amount)
                
                return {
                    "crypto_amount": crypto_amount,
                    "usd_spent": usd_amount,
                    "price_per_crypto": current_price,
                    "crypto_symbol": crypto_symbol
                }
    
    async def sell_crypto(self, user_id: int, crypto_symbol: str, crypto_amount: float) -> dict[str, Any]:
        """Продает криптовалюту за USD"""
        if crypto_symbol not in SUPPORTED_CRYPTOS:
            raise ServiceError("Неподдерживаемая криптовалюта")
        
        # Проверяем минимальную транзакцию
        min_tx = SUPPORTED_CRYPTOS[crypto_symbol]["min_transaction"]
        if crypto_amount < min_tx:
            raise ServiceError(f"Минимальная сумма для {crypto_symbol}: {format_crypto_amount(min_tx, crypto_symbol)}")
        
        async with self.services._write_lock:
            async with self.services.db.transaction() as conn:
                # Проверяем баланс криптовалюты
                current_balance = await self.get_crypto_balance(user_id, crypto_symbol)
                if current_balance < crypto_amount:
                    raise ServiceError(f"Недостаточно {crypto_symbol} на балансе")
                
                # Получаем текущую цену
                current_price = await self.get_crypto_price(crypto_symbol)
                usd_received = int(crypto_amount * current_price)
                
                # Списываем криптовалюту
                await conn.execute(
                    """
                    UPDATE crypto_balances
                    SET balance = balance - ?, updated_at = ?
                    WHERE user_id = ? AND crypto_symbol = ?
                    """,
                    (crypto_amount, self.services.now_iso(), user_id, crypto_symbol)
                )
                
                # Начисляем USD
                await self.services._change_balance_conn(conn, user_id, "usd", usd_received)
                
                # Записываем транзакцию
                await conn.execute(
                    """
                    INSERT INTO crypto_transactions (
                        user_id, crypto_symbol, transaction_type, amount, price_usd, total_usd, description, created_at
                    ) VALUES (?, ?, 'sell', ?, ?, ?, ?, ?)
                    """,
                    (user_id, crypto_symbol, crypto_amount, current_price, usd_received,
                     f"Продажа {crypto_symbol}", self.services.now_iso())
                )
                
                # Обновляем рыночные данные
                await self._update_market_after_sell(conn, crypto_symbol, usd_received, crypto_amount)
                
                return {
                    "crypto_amount": crypto_amount,
                    "usd_received": usd_received,
                    "price_per_crypto": current_price,
                    "crypto_symbol": crypto_symbol
                }
    
    async def _update_market_after_buy(self, conn, crypto_symbol: str, usd_amount: int, crypto_amount: float) -> None:
        """Обновляет рыночные данные после покупки"""
        current_price = await self.get_crypto_price(crypto_symbol)
        
        # Увеличиваем давление вверх (повышение цены)
        market_pressure = min(1.0, usd_amount / 100000)  # Чем больше покупка, тем сильнее давление
        
        # Рассчитываем новую цену
        new_price = calculate_market_price(crypto_symbol, current_price, market_pressure)
        
        # Обновляем данные рынка
        await conn.execute(
            """
            UPDATE crypto_market SET
                price_usd = ?,
                volume_24h = volume_24h + ?,
                price_change_24h = ((? - price_usd) / price_usd) * 100,
                last_updated = ?
            WHERE crypto_symbol = ?
            """,
            (new_price, usd_amount, new_price, self.services.now_iso(), crypto_symbol)
        )
    
    async def _update_market_after_sell(self, conn, crypto_symbol: str, usd_amount: int, crypto_amount: float) -> None:
        """Обновляет рыночные данные после продажи"""
        current_price = await self.get_crypto_price(crypto_symbol)
        
        # Увеличиваем давление вниз (понижение цены)
        market_pressure = max(-1.0, -usd_amount / 100000)  # Чем больше продажа, тем сильнее давление
        
        # Рассчитываем новую цену
        new_price = calculate_market_price(crypto_symbol, current_price, market_pressure)
        
        # Обновляем данные рынка
        await conn.execute(
            """
            UPDATE crypto_market SET
                price_usd = ?,
                volume_24h = volume_24h + ?,
                price_change_24h = ((? - price_usd) / price_usd) * 100,
                last_updated = ?
            WHERE crypto_symbol = ?
            """,
            (new_price, usd_amount, new_price, self.services.now_iso(), crypto_symbol)
        )
    
    async def get_user_crypto_portfolio(self, user_id: int) -> list[dict[str, Any]]:
        """Получает крипто-портфель пользователя"""
        rows = await self.services.db.fetchall(
            """
            SELECT crypto_symbol, balance, updated_at
            FROM crypto_balances
            WHERE user_id = ? AND balance > 0
            ORDER BY balance DESC
            """,
            (user_id,)
        )
        
        portfolio = []
        for row in rows:
            symbol = row["crypto_symbol"]
            crypto_info = get_crypto_display_info(symbol)
            current_price = await self.get_crypto_price(symbol)
            usd_value = float(row["balance"]) * current_price
            
            portfolio.append({
                "symbol": symbol,
                "name": crypto_info["name"],
                "emoji": crypto_info["emoji"],
                "balance": float(row["balance"]),
                "price_usd": current_price,
                "usd_value": usd_value,
                "updated_at": row["updated_at"]
            })
        
        return portfolio
    
    async def get_transaction_history(self, user_id: int, crypto_symbol: str = None, limit: int = 10) -> list[dict[str, Any]]:
        """Получает историю транзакций пользователя"""
        query = """
            SELECT crypto_symbol, transaction_type, amount, price_usd, total_usd, description, created_at
            FROM crypto_transactions
            WHERE user_id = ?
        """
        params = [user_id]
        
        if crypto_symbol:
            query += " AND crypto_symbol = ?"
            params.append(crypto_symbol)
        
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        
        rows = await self.services.db.fetchall(query, params)
        
        history = []
        for row in rows:
            crypto_info = get_crypto_display_info(row["crypto_symbol"])
            history.append({
                "symbol": row["crypto_symbol"],
                "name": crypto_info["name"],
                "emoji": crypto_info["emoji"],
                "type": row["transaction_type"],
                "amount": float(row["amount"]),
                "price_usd": float(row["price_usd"]),
                "total_usd": int(row["total_usd"]),
                "description": row["description"],
                "created_at": row["created_at"]
            })
        
        return history

# ─────────────────────────────────────────────
#  Обработчики команд
# ─────────────────────────────────────────────

def build_crypto_router(services: EconomyService) -> Router:
    """Создает роутер для команд криптовалют"""
    router = Router()
    crypto_service = CryptoService(services)
    
    @router.message(Command("crypto"))
    async def crypto_handler(message: Message) -> None:
        """Обработчик команд криптовалют"""
        args = message.text.split()[1:] if len(message.text.split()) > 1 else []
        
        if not args:
            # Справка по криптовалютам
            lines = [
                "<b>💰 Криптовалюты ECONOV</b>",
                "",
                "Доступные криптовалюты:",
            ]
            
            for symbol, crypto in SUPPORTED_CRYPTOS.items():
                lines.append(f"{crypto['emoji']} <b>{crypto['name']}</b> ({symbol})")
            
            lines.extend([
                "",
                "<b>Команды:</b>",
                "/crypto market - обзор рынка",
                "/crypto buy [символ] [сумма USD] - купить криптовалюту",
                "/crypto sell [символ] [количество] - продать криптовалюту", 
                "/crypto portfolio - ваш крипто-портфель",
                "/crypto history [символ] - история транзакций",
                "",
                "<b>Примеры:</b>",
                "/crypto buy BTC 1000 - купить Bitcoin на 1000 USD",
                "/crypto sell ETH 0.5 - продать 0.5 Ethereum",
                "",
                "Цены криптовалют меняются в зависимости от активности игроков!",
            ])
            
            await message.answer("\n".join(lines))
            return
        
        if args[0].lower() == "market":
            # Обзор рынка
            overview = await crypto_service.get_market_overview()
            
            lines = ["<b>📊 Обзор рынка криптовалют</b>", ""]
            
            for crypto in overview:
                change_emoji = "📈" if crypto["price_change_24h"] >= 0 else "📉"
                change_text = f"+{crypto['price_change_24h']:.2f}%" if crypto["price_change_24h"] >= 0 else f"{crypto['price_change_24h']:.2f}%"
                
                lines.append(
                    f"{crypto['emoji']} <b>{crypto['name']}</b> ({crypto['symbol']})\n"
                    f"💵 Цена: ${crypto['price_usd']:.2f}\n"
                    f"📊 Капитализация: ${crypto['market_cap']:,.0f}\n"
                    f"📈 Объем 24ч: ${crypto['volume_24h']:,.0f}\n"
                    f"{change_emoji} Изменение 24ч: {change_text}\n"
                )
            
            await message.answer("\n".join(lines))
        
        elif args[0].lower() == "buy":
            if len(args) < 3:
                await message.answer(format_error_message("Использование: /crypto buy [символ] [сумма USD]"))
                return
            
            symbol = args[1].upper()
            try:
                usd_amount = int(args[2])
            except ValueError:
                await message.answer(format_error_message("Сумма должна быть целым числом"))
                return
            
            try:
                result = await crypto_service.buy_crypto(message.from_user.id, symbol, usd_amount)
                crypto_info = get_crypto_display_info(symbol)
                
                lines = [
                    format_success_message("Покупка выполнена успешно!"),
                    "",
                    f"{crypto_info['emoji']} Куплено {format_crypto_amount(result['crypto_amount'], symbol)} {symbol}",
                    f"💵 Потрачено: {format_money(result['usd_spent'], 'usd')}",
                    f"💰 Цена за {symbol}: ${result['price_per_crypto']:.2f}",
                ]
                
                await message.answer("\n".join(lines))
                
            except ServiceError as e:
                await message.answer(format_error_message(str(e)))
        
        elif args[0].lower() == "sell":
            if len(args) < 3:
                await message.answer(format_error_message("Использование: /crypto sell [символ] [количество]"))
                return
            
            symbol = args[1].upper()
            try:
                crypto_amount = float(args[2])
            except ValueError:
                await message.answer(format_error_message("Количество должно быть числом"))
                return
            
            try:
                result = await crypto_service.sell_crypto(message.from_user.id, symbol, crypto_amount)
                crypto_info = get_crypto_display_info(symbol)
                
                lines = [
                    format_success_message("Продажа выполнена успешно!"),
                    "",
                    f"{crypto_info['emoji']} Продано {format_crypto_amount(result['crypto_amount'], symbol)} {symbol}",
                    f"💵 Получено: {format_money(result['usd_received'], 'usd')}",
                    f"💰 Цена за {symbol}: ${result['price_per_crypto']:.2f}",
                ]
                
                await message.answer("\n".join(lines))
                
            except ServiceError as e:
                await message.answer(format_error_message(str(e)))
        
        elif args[0].lower() == "portfolio":
            portfolio = await crypto_service.get_user_crypto_portfolio(message.from_user.id)
            
            if not portfolio:
                await message.answer(format_info_message("У вас пока нет криптовалют"))
                return
            
            total_usd = sum(crypto["usd_value"] for crypto in portfolio)
            
            lines = [
                "<b>💼 Ваш крипто-портфель</b>",
                f"💰 Общая стоимость: {format_money(int(total_usd), 'usd')}",
                "",
            ]
            
            for crypto in portfolio:
                lines.append(
                    f"{crypto['emoji']} <b>{crypto['name']}</b>\n"
                    f"💰 Баланс: {format_crypto_amount(crypto['balance'], crypto['symbol'])} {crypto['symbol']}\n"
                    f"💵 Стоимость: {format_money(int(crypto['usd_value']), 'usd')}\n"
                )
            
            await message.answer("\n".join(lines))
        
        elif args[0].lower() == "history":
            symbol = args[1].upper() if len(args) > 1 else None
            history = await crypto_service.get_transaction_history(message.from_user.id, symbol)
            
            if not history:
                await message.answer(format_info_message("История транзакций пуста"))
                return
            
            lines = ["<b>📜 История транзакций</b>", ""]
            
            for tx in history:
                type_emoji = "🟢" if tx["type"] == "buy" else "🔴"
                lines.append(
                    f"{type_emoji} {tx['emoji']} {tx['type'].title()} {format_crypto_amount(tx['amount'], tx['symbol'])} {tx['symbol']}\n"
                    f"💰 Цена: ${tx['price_usd']:.2f} | 💵 Сумма: {format_money(tx['total_usd'], 'usd')}\n"
                    f"📅 {tx['created_at']}\n"
                )
            
            await message.answer("\n".join(lines))
        
        else:
            await message.answer(format_error_message("Неизвестная команда. Используйте /crypto для справки"))
    
    return router

# ─────────────────────────────────────────────
#  Интеграция с основным ботом
# ─────────────────────────────────────────────

"""
Для интеграции криптовалютной системы:

1. В main.py добавьте:
   from bot.crypto import build_crypto_router, CRYPTO_SCHEMA
   dispatcher.include_router(build_crypto_router(services))

2. В database.py добавьте в SCHEMA:
   CRYPTO_SCHEMA

3. При инициализации базы данных вызовите:
   await crypto_service.initialize_crypto_market()
"""

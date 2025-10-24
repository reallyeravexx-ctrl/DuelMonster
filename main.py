import asyncio
import sqlite3
import logging
import random
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Инициализация бота
bot = Bot(token="8072175427:AAGcu8QakIwdi-36lRrNEWl7Fky5pGKFdlY")
dp = Dispatcher()

# Инициализация БД
def init_db():
    conn = sqlite3.connect('duel.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER,
            chat_id INTEGER,
            username TEXT,
            wins INTEGER DEFAULT 0,
            losses INTEGER DEFAULT 0,
            points INTEGER DEFAULT 0,
            gold INTEGER DEFAULT 100,
            level INTEGER DEFAULT 1,
            exp INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, chat_id)
        )
    ''')
    
    conn.commit()
    conn.close()

# Класс для работы с дуэлями
class DuelManager:
    def __init__(self):
        self.active_duels = {}
    
    def create_duel(self, chat_id, initiator_id, target_id, initiator_name, target_name, bet=0):
        duel_id = f"{chat_id}_{initiator_id}_{target_id}_{datetime.now().timestamp()}"
        self.active_duels[duel_id] = {
            'initiator_id': initiator_id,
            'target_id': target_id,
            'initiator_name': initiator_name,
            'target_name': target_name,
            'chat_id': chat_id,
            'bet': bet,
            'created_at': datetime.now(),
            'round': 1,
            'initiator_ready': False,
            'target_ready': False,
            'initiator_hit': False,
            'target_hit': False,
            'winner': None
        }
        
        # Автоматическое удаление дуэли через 60 секунд неактивности
        asyncio.create_task(self.remove_duel_after_timeout(duel_id, 60))
        return duel_id
    
    async def remove_duel_after_timeout(self, duel_id, timeout=60):
        await asyncio.sleep(timeout)
        if duel_id in self.active_duels:
            duel = self.active_duels[duel_id]
            if not duel['winner']:
                # Возвращаем ставку если была
                if duel['bet'] > 0:
                    user_manager.add_gold(duel['initiator_id'], duel['chat_id'], duel['bet'])
                    user_manager.add_gold(duel['target_id'], duel['chat_id'], duel['bet'])
                
                # Уведомляем о таймауте
                try:
                    await bot.send_message(
                        duel['chat_id'],
                        "⏰ Дуэль отменена due to inactivity!",
                        reply_markup=get_after_duel_keyboard()
                    )
                except Exception as e:
                    logger.error(f"Error sending timeout message: {e}")
                self.remove_duel(duel_id)
    
    def get_duel(self, duel_id):
        return self.active_duels.get(duel_id)
    
    def make_shot(self, duel_id, user_id):
        if duel_id not in self.active_duels:
            return None
        
        duel = self.active_duels[duel_id]
        
        # Помечаем игрока как готового к выстрелу
        if user_id == duel['initiator_id']:
            duel['initiator_ready'] = True
        elif user_id == duel['target_id']:
            duel['target_ready'] = True
        
        # Если оба готовы - определяем попадания
        if duel['initiator_ready'] and duel['target_ready']:
            # Определяем попадания (25% шанс)
            duel['initiator_hit'] = random.random() <= 0.25
            duel['target_hit'] = random.random() <= 0.25
            
            # Определяем победителя раунда
            if duel['initiator_hit'] and not duel['target_hit']:
                duel['winner'] = duel['initiator_id']
                return 'initiator_win'
            elif duel['target_hit'] and not duel['initiator_hit']:
                duel['winner'] = duel['target_id']
                return 'target_win'
            elif duel['initiator_hit'] and duel['target_hit']:
                # Оба попали - случайный победитель
                duel['winner'] = random.choice([duel['initiator_id'], duel['target_id']])
                return 'both_hit'
            else:
                # Оба промахнулись - следующий раунд
                duel['round'] += 1
                duel['initiator_ready'] = False
                duel['target_ready'] = False
                return 'next_round'
        
        return 'waiting'  # Ожидаем второго игрока
    
    def remove_duel(self, duel_id):
        if duel_id in self.active_duels:
            del self.active_duels[duel_id]

duel_manager = DuelManager()

# Класс для работы с пользователями
class UserManager:
    def __init__(self):
        self.conn = sqlite3.connect('duel.db', check_same_thread=False)
    
    def get_or_create_user(self, user_id, chat_id, username):
        cursor = self.conn.cursor()
        cursor.execute(
            'SELECT * FROM users WHERE user_id = ? AND chat_id = ?',
            (user_id, chat_id)
        )
        user = cursor.fetchone()
        
        if not user:
            cursor.execute(
                'INSERT INTO users (user_id, chat_id, username, wins, losses, points, gold, level, exp) VALUES (?, ?, ?, 0, 0, 0, 100, 1, 0)',
                (user_id, chat_id, username)
            )
            self.conn.commit()
            cursor.execute(
                'SELECT * FROM users WHERE user_id = ? AND chat_id = ?',
                (user_id, chat_id)
            )
            user = cursor.fetchone()
        
        return user
    
    def update_stats(self, user_id, chat_id, won=True):
        cursor = self.conn.cursor()
        
        if won:
            cursor.execute(
                'UPDATE users SET wins = wins + 1, points = points + 1, exp = exp + 10 WHERE user_id = ? AND chat_id = ?',
                (user_id, chat_id)
            )
        else:
            cursor.execute(
                'UPDATE users SET losses = losses + 1, points = points - 1, exp = exp + 5 WHERE user_id = ? AND chat_id = ?',
                (user_id, chat_id)
            )
        
        # Проверка уровня
        cursor.execute(
            'SELECT exp, level FROM users WHERE user_id = ? AND chat_id = ?',
            (user_id, chat_id)
        )
        result = cursor.fetchone()
        if result:
            exp, level = result
            new_level = exp // 100 + 1
            if new_level > level:
                cursor.execute(
                    'UPDATE users SET level = ?, gold = gold + 50 WHERE user_id = ? AND chat_id = ?',
                    (new_level, user_id, chat_id)
                )
        
        self.conn.commit()
    
    def add_gold(self, user_id, chat_id, amount):
        cursor = self.conn.cursor()
        cursor.execute(
            'UPDATE users SET gold = gold + ? WHERE user_id = ? AND chat_id = ?',
            (amount, user_id, chat_id)
        )
        self.conn.commit()
    
    def get_top_users(self, chat_id, limit=10):
        cursor = self.conn.cursor()
        cursor.execute(
            'SELECT username, wins, losses, points, level, gold FROM users WHERE chat_id = ? ORDER BY points DESC LIMIT ?',
            (chat_id, limit)
        )
        return cursor.fetchall()
    
    def get_user_stats(self, user_id, chat_id):
        cursor = self.conn.cursor()
        cursor.execute(
            'SELECT username, wins, losses, points, gold, level, exp FROM users WHERE user_id = ? AND chat_id = ?',
            (user_id, chat_id)
        )
        return cursor.fetchone()
    
    def get_rich_users(self, chat_id, limit=10):
        cursor = self.conn.cursor()
        cursor.execute(
            'SELECT username, gold, level FROM users WHERE chat_id = ? ORDER BY gold DESC LIMIT ?',
            (chat_id, limit)
        )
        return cursor.fetchall()

user_manager = UserManager()

# Клавиатуры
def get_main_keyboard():
    keyboard = [
        [InlineKeyboardButton(text="⚔️ Вызвать на дуэль", callback_data="how_to_duel")],
        [InlineKeyboardButton(text="💰 Золотая дуэль", callback_data="gold_duel_info")],
        [InlineKeyboardButton(text="📊 Моя статистика", callback_data="my_stats"),
         InlineKeyboardButton(text="🏆 Топ игроков", callback_data="top_players")],
        [InlineKeyboardButton(text="💰 Богачи", callback_data="rich_players"),
         InlineKeyboardButton(text="🎁 Ежедневная награда", callback_data="daily_reward")],
        [InlineKeyboardButton(text="📖 Правила", callback_data="rules")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def get_duel_keyboard(duel_id):
    keyboard = [
        [InlineKeyboardButton(text="🔫 ВЫСТРЕЛИТЬ!", callback_data=f"shoot_{duel_id}")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def get_gold_duel_keyboard():
    keyboard = [
        [InlineKeyboardButton(text="💰 Дуэль на 10 золота", callback_data="gold_duel_10")],
        [InlineKeyboardButton(text="💰 Дуэль на 25 золота", callback_data="gold_duel_25")],
        [InlineKeyboardButton(text="💰 Дуэль на 50 золота", callback_data="gold_duel_50")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def get_after_duel_keyboard():
    keyboard = [
        [InlineKeyboardButton(text="⚔️ Новая дуэль", callback_data="how_to_duel"),
         InlineKeyboardButton(text="📊 Статистика", callback_data="my_stats")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def get_how_to_duel_keyboard():
    keyboard = [
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

# Команды
@dp.message(Command("start"))
async def start_command(message: types.Message):
    text = (
        "🎯 **GunDuel Bot** 🎯\n\n"
        "💥 *Новые фичи:*\n"
        "• 🎯 Только 25% шанс попадания!\n" 
        "• 🔫 Дуэль идет до победы!\n"
        "• 💰 Золото и ставки\n"
        "• 📈 Уровни и опыт\n"
        "• 🎁 Ежедневные награды\n\n"
        "**Способы вызова на дуэль:**\n"
        "1. `/duel @username` - обычная дуэль\n"
        "2. Ответить на сообщение командой `/duel`\n"
        "3. `/duel @username 50` - дуэль на ставку"
    )
    
    await message.answer(text, reply_markup=get_main_keyboard(), parse_mode='Markdown')

@dp.message(Command("duel"))
async def duel_command(message: types.Message):
    # Парсим команду с возможной ставкой
    parts = message.text.split()
    bet = 0
    
    if len(parts) > 2 and parts[2].isdigit():
        bet = int(parts[2])
    
    # Проверяем, есть ли упоминание в сообщении
    if message.entities:
        for entity in message.entities:
            if entity.type == "mention":
                username = message.text[entity.offset:entity.offset + entity.length]
                await handle_duel_by_username(message, username, bet)
                return
            elif entity.type == "text_mention":
                target_user = entity.user
                await create_duel(message, message.from_user, target_user, bet)
                return
    
    # Проверяем, есть ли reply на сообщение
    if message.reply_to_message:
        target_user = message.reply_to_message.from_user
        await create_duel(message, message.from_user, target_user, bet)
        return
    
    # Если нет ни упоминания, ни reply - показываем инструкцию
    await show_how_to_duel(message)

# ... остальные команды остаются такими же ...

@dp.callback_query(F.data.startswith("shoot_"))
async def process_shoot(callback: types.CallbackQuery):
    duel_id = callback.data.replace("shoot_", "")
    user_id = callback.from_user.id
    username = callback.from_user.username or callback.from_user.first_name
    
    duel = duel_manager.get_duel(duel_id)
    
    if not duel:
        await callback.answer('Дуэль уже завершена!', show_alert=True)
        return
    
    # Проверяем, может ли пользователь стрелять в этой дуэли
    if user_id not in [duel['initiator_id'], duel['target_id']]:
        await callback.answer('Вы не участник этой дуэли!', show_alert=True)
        return
    
    # Делаем выстрел
    result = duel_manager.make_shot(duel_id, user_id)
    
    if result == 'waiting':
        # Ожидаем второго игрока
        shooter_name = duel['initiator_name'] if user_id == duel['initiator_id'] else duel['target_name']
        await callback.answer(f'{shooter_name} готов к выстрелу! Ждем соперника...', show_alert=False)
        
        # Обновляем сообщение
        participants_text = (
            f"🔫 **РАУНД {duel['round']}**\n\n"
            f"Участники:\n"
            f"• {duel['initiator_name']} {'✅' if duel['initiator_ready'] else '❌'}\n"
            f"• {duel['target_name']} {'✅' if duel['target_ready'] else '❌'}\n\n"
            f"Ожидаем второго участника..."
        )
        try:
            await callback.message.edit_text(
                participants_text,
                reply_markup=get_duel_keyboard(duel_id)
            )
        except Exception as e:
            logger.error(f"Error editing message: {e}")
    
    elif result == 'next_round':
        # Оба промахнулись - следующий раунд
        await callback.answer('Оба промахнулись! Следующий раунд...', show_alert=False)
        
        round_text = (
            f"💥 **РАУНД {duel['round']-1} ЗАВЕРШЕН!**\n\n"
            f"🎯 {duel['initiator_name']}: ПРОМАХ!\n"
            f"🎯 {duel['target_name']}: ПРОМАХ!\n\n"
            f"🔫 **НАЧИНАЕМ РАУНД {duel['round']}!**\n\n"
            f"Шанс попадания: 25%\n"
            f"Дуэль продолжается!"
        )
        
        try:
            await callback.message.edit_text(
                round_text,
                reply_markup=get_duel_keyboard(duel_id)
            )
        except Exception as e:
            logger.error(f"Error editing message: {e}")
    
    elif result in ['initiator_win', 'target_win', 'both_hit']:
        # Есть победитель
        if result == 'initiator_win':
            winner_id = duel['initiator_id']
            loser_id = duel['target_id']
            winner_name = duel['initiator_name']
            loser_name = duel['target_name']
            winner_hit = duel['initiator_hit']
            loser_hit = duel['target_hit']
        else:
            winner_id = duel['target_id']
            loser_id = duel['initiator_id']
            winner_name = duel['target_name']
            loser_name = duel['initiator_name']
            winner_hit = duel['target_hit']
            loser_hit = duel['initiator_hit']
        
        # Обновляем статистику
        user_manager.update_stats(winner_id, duel['chat_id'], won=True)
        user_manager.update_stats(loser_id, duel['chat_id'], won=False)
        
        # Обрабатываем ставку
        bet_text = ""
        if duel['bet'] > 0:
            user_manager.add_gold(winner_id, duel['chat_id'], duel['bet'] * 2)
            bet_text = f"\n💰 **Выигрыш:** {duel['bet'] * 2} золота!"
        
        # Получаем обновленную статистику
        winner_stats = user_manager.get_user_stats(winner_id, duel['chat_id'])
        loser_stats = user_manager.get_user_stats(loser_id, duel['chat_id'])
        
        # Текст результата
        if result == 'both_hit':
            hit_text = "💥 **ОБА ПОПАЛИ!** Победитель выбран случайно!"
        else:
            hit_text = f"🎯 **{winner_name} ПОПАЛ!** {loser_name} промахнулся!"
        
        result_text = (
            f"🎯 **ДУЭЛЬ ЗАВЕРШЕНА!**\n\n"
            f"🏆 **ПОБЕДИТЕЛЬ:** {winner_name}\n"
            f"💀 **ПРОИГРАВШИЙ:** {loser_name}\n"
            f"🔫 **Раундов:** {duel['round']}\n"
            f"{hit_text}\n"
            f"{bet_text}\n\n"
            f"📊 **Обновленная статистика:**\n"
            f"• {winner_name}: {winner_stats[3]} очков (+1)\n"
            f"• {loser_name}: {loser_stats[3]} очков (-1)"
        )
        
        try:
            await callback.message.edit_text(
                result_text,
                reply_markup=get_after_duel_keyboard(),
                parse_mode='Markdown'
            )
        except Exception as e:
            logger.error(f"Error editing message: {e}")
        
        duel_manager.remove_duel(duel_id)

# Вспомогательные функции
async def handle_duel_by_username(message: types.Message, username: str, bet: int = 0):
    clean_username = username.lstrip('@')
    await message.reply(
        f"❌ Для вызова на дуэль используй ответ на сообщение:\n"
        f"`/duel @username {bet if bet > 0 else ''}`",
        parse_mode='Markdown'
    )

async def create_duel(message: types.Message, initiator: types.User, target: types.User, bet: int = 0):
    if initiator.id == target.id:
        await message.reply("❌ Нельзя вызвать на дуэль самого себя!")
        return
    
    if target.is_bot:
        await message.reply("❌ Нельзя вызвать на дуэль бота!")
        return
    
    # Проверяем достаточно ли золота для ставки
    if bet > 0:
        initiator_stats = user_manager.get_user_stats(initiator.id, message.chat.id)
        target_stats = user_manager.get_user_stats(target.id, message.chat.id)
        
        if not initiator_stats or initiator_stats[4] < bet:
            await message.reply(f"❌ У тебя недостаточно золота для ставки {bet}!")
            return
        if not target_stats or target_stats[4] < bet:
            await message.reply(f"❌ У соперника недостаточно золота для ставки {bet}!")
            return
        
        # Списываем ставку
        user_manager.add_gold(initiator.id, message.chat.id, -bet)
        user_manager.add_gold(target.id, message.chat.id, -bet)
    
    initiator_name = initiator.username or initiator.first_name
    target_name = target.username or target.first_name
    
    duel_id = duel_manager.create_duel(
        message.chat.id,
        initiator.id,
        target.id,
        initiator_name,
        target_name,
        bet
    )
    
    user_manager.get_or_create_user(initiator.id, message.chat.id, initiator_name)
    user_manager.get_or_create_user(target.id, message.chat.id, target_name)
    
    bet_text = f"\n💰 **Ставка:** {bet} золота!" if bet > 0 else ""
    
    duel_text = (
        f"⚔️ **ДУЭЛЬ НАЧАЛАСЬ!** ⚔️\n\n"
        f"🔫 {initiator_name} вызвал на дуэль {target_name}!\n"
        f"{bet_text}\n\n"
        f"🎯 **Шанс попадания:** 25%\n"
        f"🔫 **Дуэль идет до победы!**\n"
        f"💥 **Можно промахнуться!**\n\n"
        f"**Участники:**\n"
        f"• {initiator_name}\n"
        f"• {target_name}\n\n"
        f"**РАУНД 1** - нажмите кнопку ВЫСТРЕЛИТЬ!"
    )
    
    await message.reply(
        duel_text,
        reply_markup=get_duel_keyboard(duel_id),
        parse_mode='Markdown'
    )

async def show_how_to_duel(message):
    text = (
        "🎯 **Как вызвать на дуэль:**\n\n"
        "**Способ 1 - Ответ на сообщение:**\n"
        "1. Найди сообщение пользователя\n"
        "2. Ответь на него командой `/duel`\n"
        "3. Готово! Дуэль начнется\n\n"
        "**Способ 2 - Через команду:**\n"
        "Напиши в чат: `/duel @username`\n\n"
        "**Для дуэли на золото:**\n"
        "`/duel @username 50` - дуэль на 50 золота\n\n"
        "**Дуэль идет до победы!**\n"
        "• Шанс попадания: 25%\n"
        "• Можно играть несколько раундов\n"
        "• Побеждает первый попавший"
    )
    
    if isinstance(message, types.CallbackQuery):
        await message.message.edit_text(text, reply_markup=get_how_to_duel_keyboard(), parse_mode='Markdown')
    else:
        await message.answer(text, reply_markup=get_how_to_duel_keyboard(), parse_mode='Markdown')

# ... остальные вспомогательные функции остаются такими же ...

async def show_rules(message):
    text = (
        "📖 **ПРАВИЛА ДУЭЛИ**\n\n"
        "🎯 **Основное:**\n"
        "• Шанс попадания: 25%\n"
        "• Дуэль идет ДО ПОБЕДЫ!\n"
        "• Можно играть несколько раундов\n"
        "• Побеждает первый попавший\n\n"
        "⚔️ **Процесс дуэли:**\n"
        "1. Оба игрока нажимают 'ВЫСТРЕЛИТЬ!'\n"
        "2. Определяются попадания (25% шанс)\n"
        "3. Если оба промахнулись - новый раунд\n"
        "4. Если кто-то попал - он победитель\n\n"
        "💰 **Экономика:**\n"
        "• Начинаешь с 100 золота\n"
        "• Победитель забирает ставку ×2\n"
        "• +10 опыта за победу, +5 за поражение\n"
        "• Новый уровень каждые 100 опыта\n\n"
        "🎁 **Ежедневная награда:**\n"
        "• От 20 до 50 золота каждый день!"
    )
    
    if isinstance(message, types.CallbackQuery):
        await message.message.answer(text, parse_mode='Markdown', reply_markup=get_main_keyboard())
    else:
        await message.answer(text, parse_mode='Markdown', reply_markup=get_main_keyboard())

async def main():
    init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
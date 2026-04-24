# Telegram-бот для школьной библиотеки (Версия 2.1)

import telebot
from telebot.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
import time
import requests

# ================== НАСТРОЙКИ ==================
BOT_TOKEN = '**empty for privacy reasons**'  
SHEET_ID = '**empty for privacy reasons**'    
CREDENTIALS_FILE = 'creds.json'

CLASSES = ["1А", "1Б", "2А", "2Б", "3А", "3Б", "4А", "4Б", "5А", "5Б",
           "6А", "6Б", "7А", "7Б", "8А", "8Б", "9А", "9Б", "10А", "10Б", "11А", "11Б"]

PER_PAGE = 5
# ===============================================

scopes = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=scopes)
gc = gspread.authorize(creds)
spreadsheet = gc.open_by_key(SHEET_ID)

books_ws = spreadsheet.get_worksheet(0)      
users_ws = spreadsheet.get_worksheet(1)      
bookings_ws = spreadsheet.get_worksheet(2)   

bot = telebot.TeleBot(BOT_TOKEN)

user_states = {}
user_temp_data = {}
search_sessions = {}
my_sessions = {}

# ====================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ======================
def get_current_datetime():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def get_all_books():
    try:
        data = books_ws.get_all_values()[1:]
    except:
        return []
    books = []
    for i, row in enumerate(data):
        if len(row) < 3 or not row[0].strip() or not row[1].strip():
            continue
        try:
            available = int(row[2].strip() or 0)
        except ValueError:
            available = 0
        books.append({
            'row': i + 2,
            'author': row[0].strip(),
            'title': row[1].strip(),
            'available': available
        })
    return books


def get_matching_books(query=None):
    if not query:
        return []
    query = query.lower()
    return [book for book in get_all_books() 
            if query in book['author'].lower() or query in book['title'].lower()]


def find_book_row(author, title):
    try:
        data = books_ws.get_all_values()[1:]
    except:
        return None
    for i, row in enumerate(data):
        if len(row) > 1 and row[0].strip() == author and row[1].strip() == title:
            return i + 2
    return None


def get_user_bookings(user_id):
    user_id_str = str(user_id)
    try:
        data = bookings_ws.get_all_values()[1:]  # пропускаем заголовки
    except:
        return []
    bookings = []
    for i, row in enumerate(data):
        if len(row) > 0 and str(row[0]).strip() == user_id_str:
            bookings.append({
                'row': i + 2,
                'author': row[1].strip() if len(row) > 1 else "",
                'title': row[2].strip() if len(row) > 2 else "",
                'status': row[3].strip() if len(row) > 3 else "booked",
                'date': row[4].strip() if len(row) > 4 else ""
            })
    return bookings


def main_keyboard():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(KeyboardButton("🔍 Поиск книг"))
    markup.add(KeyboardButton("📚 Мои бронирования"))
    return markup


def get_user_fullname(user_id):
    user_id_str = str(user_id)
    for row in users_ws.get_all_values()[1:]:
        if len(row) > 0 and str(row[0]).strip() == user_id_str:
            return row[1].strip() if len(row) > 1 else None
    return None


# ====================== ОТОБРАЖЕНИЕ ======================
def show_search_results(chat_id, user_id, edit=False, message_id=None):
    session = search_sessions.get(user_id)
    if not session:
        return
    query = session['query']
    page = session.get('page', 0)

    matching = get_matching_books(query)
    total = len(matching)
    total_pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    session['page'] = page

    start = page * PER_PAGE
    page_books = matching[start:start + PER_PAGE]

    text = f"<b>🔍 Результаты по запросу:</b> {query}\n"
    text += f"<b>Найдено:</b> {total} | <b>Страница:</b> {page + 1}/{total_pages}\n\n"

    if not page_books:
        text += "😔 Ничего не найдено."
        markup = None
    else:
        for idx, book in enumerate(page_books):
            text += (f"<b>{start + idx + 1}.</b> {book['author']} — {book['title']}\n"
                     f"<b>В наличии:</b> {book['available']} шт.\n\n")

        markup = InlineKeyboardMarkup(row_width=1)
        for book in page_books:
            if book['available'] > 0:
                markup.add(InlineKeyboardButton("📖 Забронировать", callback_data=f"book_{book['row']}"))
            else:
                markup.add(InlineKeyboardButton("❌ Нет в наличии", callback_data="ignore"))

        if total_pages > 1:
            pag = []
            if page > 0:
                pag.append(InlineKeyboardButton("⬅️ Назад", callback_data="prev_search"))
            pag.append(InlineKeyboardButton(f"📄 {page+1}/{total_pages}", callback_data="ignore"))
            if page < total_pages - 1:
                pag.append(InlineKeyboardButton("➡️ Вперёд", callback_data="next_search"))
            markup.add(*pag)

    if edit and message_id:
        bot.edit_message_text(text, chat_id, message_id, parse_mode='HTML', reply_markup=markup)
    else:
        bot.send_message(chat_id, text, parse_mode='HTML', reply_markup=markup)


def show_my_books(chat_id, user_id, edit=False, message_id=None):
    session = my_sessions.get(user_id)
    if not session:
        return
    page = session.get('page', 0)
    matching = get_user_bookings(user_id)
    total = len(matching)
    total_pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    session['page'] = page

    start = page * PER_PAGE
    page_books = matching[start:start + PER_PAGE]

    text = f"<b>📚 Ваши бронирования и долги</b>\n"
    text += f"<b>Всего:</b> {total} | <b>Страница:</b> {page + 1}/{total_pages}\n\n"

    if not page_books:
        text += "У вас пока нет бронирований и долгов."
        markup = None
    else:
        for idx, b in enumerate(page_books):
            status_text = "📌 Забронировано" if b['status'] == "booked" else "📖 Взято (долг)"
            text += (f"<b>{start + idx + 1}.</b> {b['author']} — {b['title']}\n"
                     f"{status_text}\n"
                     f"Дата: {b['date'] or '—'}\n\n")

        markup = InlineKeyboardMarkup(row_width=2)
        for b in page_books:
            if b['status'] == "booked":
                markup.add(
                    InlineKeyboardButton("❌ Отменить", callback_data=f"cancel_{b['row']}"),
                    InlineKeyboardButton("✅ Я забрал", callback_data=f"take_{b['row']}")
                )
            else:
                markup.add(InlineKeyboardButton("📖 Вернуть книгу", callback_data=f"return_{b['row']}"))

        if total_pages > 1:
            pag = []
            if page > 0:
                pag.append(InlineKeyboardButton("⬅️ Назад", callback_data="prev_my"))
            pag.append(InlineKeyboardButton(f"📄 {page+1}/{total_pages}", callback_data="ignore"))
            if page < total_pages - 1:
                pag.append(InlineKeyboardButton("➡️ Вперёд", callback_data="next_my"))
            markup.add(*pag)

    if edit and message_id:
        bot.edit_message_text(text, chat_id, message_id, parse_mode='HTML', reply_markup=markup)
    else:
        bot.send_message(chat_id, text, parse_mode='HTML', reply_markup=markup)


# ====================== ОБРАБОТЧИКИ ======================
@bot.message_handler(commands=['start'])
def start(message):
    user_id = message.from_user.id
    chat_id = message.chat.id

    if get_user_fullname(user_id):
        bot.send_message(chat_id, "👋 Добро пожаловать обратно!", reply_markup=main_keyboard())
    else:
        user_states[user_id] = 'await_name'
        bot.send_message(chat_id,
                         "Привет! 👋\nДля использования бота нужно зарегистрироваться.\n\nВведите ваше **Имя и Фамилию** (например: Иван Иванов):",
                         parse_mode='HTML', reply_markup=telebot.types.ReplyKeyboardRemove())


@bot.message_handler(content_types=['text'])
def handle_text(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    text = message.text.strip()

    if user_states.get(user_id) == 'await_name':
        if len(text.split()) < 2:
            bot.send_message(chat_id, "Введите **Имя и Фамилию** через пробел.")
            return
        user_temp_data[user_id] = {'name': text}
        user_states[user_id] = 'await_class'
        markup = InlineKeyboardMarkup(row_width=3)
        for cls in CLASSES:
            markup.add(InlineKeyboardButton(cls, callback_data=f"class_{cls}"))
        bot.send_message(chat_id, "Отлично! Теперь выберите ваш класс:", reply_markup=markup)
        return

    if user_states.get(user_id) == 'await_query':
        search_sessions[user_id] = {'query': text, 'page': 0}
        user_states.pop(user_id, None)
        show_search_results(chat_id, user_id)
        bot.send_message(chat_id, "Управляйте результатами кнопками ниже 👇", reply_markup=main_keyboard())
        return

    if text == "🔍 Поиск книг":
        if not get_user_fullname(user_id):
            bot.send_message(chat_id, "Сначала зарегистрируйтесь (/start)")
            return
        user_states[user_id] = 'await_query'
        bot.send_message(chat_id, "Введите запрос (автор или название книги):",
                         reply_markup=telebot.types.ReplyKeyboardRemove())
        return

    elif text == "📚 Мои бронирования":
        if not get_user_fullname(user_id):
            bot.send_message(chat_id, "Сначала зарегистрируйтесь (/start)")
            return
        my_sessions[user_id] = {'page': 0}
        show_my_books(chat_id, user_id)
        return

    else:
        bot.send_message(chat_id, "Используйте кнопки меню ниже 👇", reply_markup=main_keyboard())


@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    user_id = call.from_user.id
    data = call.data
    chat_id = call.message.chat.id
    msg_id = call.message.message_id

    if data == "ignore":
        bot.answer_callback_query(call.id)
        return

    # Регистрация класса
    if data.startswith("class_"):
        if user_states.get(user_id) != 'await_class':
            return
        cls = data[6:]
        full_name = user_temp_data.get(user_id, {}).get('name')
        if full_name:
            try:
                users_ws.append_row([str(user_id), full_name, cls])
                bot.edit_message_text(f"✅ Регистрация завершена!\nКласс: {cls}", chat_id, msg_id)
                bot.send_message(chat_id, "Добро пожаловать в библиотеку!", reply_markup=main_keyboard())
                user_states.pop(user_id, None)
                user_temp_data.pop(user_id, None)
            except Exception as e:
                print("Ошибка регистрации:", e)
        return

    # Бронирование книги
    if data.startswith("book_"):
        try:
            row = int(data[5:])
            avail = int(books_ws.cell(row, 3).value or 0)
            if avail <= 0:
                bot.answer_callback_query(call.id, "❌ Нет доступных экземпляров!")
                return

            author = books_ws.cell(row, 1).value.strip()
            title = books_ws.cell(row, 2).value.strip()

            books_ws.update_cell(row, 3, str(avail - 1))
            current_time = get_current_datetime()
            bookings_ws.append_row([str(user_id), author, title, "booked", current_time])

            bot.answer_callback_query(call.id, "✅ Книга забронирована!")
            if user_id in search_sessions:
                show_search_results(chat_id, user_id, edit=True, message_id=msg_id)
        except Exception as e:
            print("Ошибка бронирования:", e)
            bot.answer_callback_query(call.id, "Произошла ошибка!")
        return

    # Отметить как "Я забрал книгу"
    if data.startswith("take_"):
        try:
            booking_row = int(data[5:])
            row_data = bookings_ws.row_values(booking_row)
            if str(row_data[0]) != str(user_id) or (len(row_data) > 3 and row_data[3] != "booked"):
                bot.answer_callback_query(call.id, "Это не ваша бронь!")
                return
            bookings_ws.update_cell(booking_row, 4, "taken")
            bot.answer_callback_query(call.id, "✅ Книга отмечена как взята (долг)")
            if user_id in my_sessions:
                show_my_books(chat_id, user_id, edit=True, message_id=msg_id)
        except Exception as e:
            print("Ошибка take:", e)
        return

    # Отмена брони или возврат книги
    if data.startswith("cancel_") or data.startswith("return_"):
        try:
            booking_row = int(data[7:])
            row_data = bookings_ws.row_values(booking_row)

            if str(row_data[0]) != str(user_id):
                bot.answer_callback_query(call.id, "Это не ваша запись!")
                return

            status = row_data[3] if len(row_data) > 3 else ""
            is_return = data.startswith("return_")

            if is_return and status != "taken":
                bot.answer_callback_query(call.id, "Можно вернуть только взятые книги!")
                return
            if not is_return and status != "booked":
                bot.answer_callback_query(call.id, "Можно отменить только забронированные!")
                return

            # Удаляем запись
            bookings_ws.delete_rows(booking_row)

            # Возвращаем экземпляр в наличие
            author = row_data[1].strip() if len(row_data) > 1 else ""
            title = row_data[2].strip() if len(row_data) > 2 else ""
            book_row = find_book_row(author, title)
            if book_row:
                avail = int(books_ws.cell(book_row, 3).value or 0)
                books_ws.update_cell(book_row, 3, str(avail + 1))

            msg = "✅ Книга возвращена!" if is_return else "✅ Бронь отменена!"
            bot.answer_callback_query(call.id, msg)

            if user_id in my_sessions:
                show_my_books(chat_id, user_id, edit=True, message_id=msg_id)
        except Exception as e:
            print("Ошибка отмены/возврата:", e)
        return

    # Пагинация
    if data in ("prev_search", "next_search") and user_id in search_sessions:
        delta = -1 if data == "prev_search" else 1
        search_sessions[user_id]['page'] = max(0, search_sessions[user_id]['page'] + delta)
        show_search_results(chat_id, user_id, edit=True, message_id=msg_id)

    if data in ("prev_my", "next_my") and user_id in my_sessions:
        delta = -1 if data == "prev_my" else 1
        my_sessions[user_id]['page'] = max(0, my_sessions[user_id]['page'] + delta)
        show_my_books(chat_id, user_id, edit=True, message_id=msg_id)

    bot.answer_callback_query(call.id)


# ====================== ЗАПУСК БОТА ======================
if __name__ == '__main__':
    print("Бот запущен... (версия 2.1 — стабильная)")
    
    while True:
        try:
            bot.infinity_polling(
                none_stop=True,
                interval=0,
                timeout=60,
                long_polling_timeout=60,
                allowed_updates=["message", "callback_query"]
            )
        except requests.exceptions.ReadTimeout:
            print("[!] ReadTimeout. Перезапуск через 5 секунд...")
            time.sleep(5)
        except requests.exceptions.ConnectionError:
            print("[!] ConnectionError. Перезапуск через 10 секунд...")
            time.sleep(10)
        except Exception as e:
            print(f"[!] Неизвестная ошибка: {e}")
            time.sleep(10)

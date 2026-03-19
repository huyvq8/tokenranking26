
from telegram import Bot

def send_report(token, chat_id, text):

    bot = Bot(token=token)
    bot.send_message(chat_id=chat_id, text=text)

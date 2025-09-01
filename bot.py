import os
import logging
import io
import qrcode
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
    CallbackQueryHandler,
)

import database

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Load environment variables from .env file
load_dotenv()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ADMIN_USER_ID = os.getenv("ADMIN_USER_ID")
USDT_TRC20_ADDRESS = os.getenv("USDT_TRC20_ADDRESS")

# Conversation states
# Deposit states
AWAIT_AMOUNT, AWAIT_TXN_HASH = range(2)
# Order states
AWAIT_RAM, AWAIT_CPU, AWAIT_STORAGE, AWAIT_PORT, CONFIRM_ORDER = range(2, 7)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Sends a welcome message when the /start command is issued."""
    user = update.effective_user
    logger.info(f"User {user.id} ({user.username}) started the bot.")

    database.add_user(user.id)

    welcome_message = (
        f"Welcome, {user.first_name}!\n\n"
        "I am your RDP Bot. I can help you purchase custom RDP plans.\n\n"
        "Here are the available commands:\n"
        "/start - Show this welcome message\n"
        "/balance - Check your account balance\n"
        "/deposit - Add funds to your account\n"
        "/order - Order a new RDP\n"
    )

    await update.message.reply_text(welcome_message)

async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Shows the user their current balance."""
    user_id = update.effective_user.id
    user_balance = database.get_user_balance(user_id)
    if user_balance is not None:
        await update.message.reply_text(f"Your current balance is: ${user_balance:.2f}")
    else:
        await update.message.reply_text("Could not retrieve your balance. Please try again later.")

# --- Deposit Conversation ---
async def deposit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    logger.info(f"User {user.id} initiated a deposit.")
    if not USDT_TRC20_ADDRESS:
        await update.message.reply_text("Deposits are currently disabled. Please contact support.")
        return ConversationHandler.END
    qr_img = qrcode.make(USDT_TRC20_ADDRESS)
    bio = io.BytesIO()
    bio.name = 'qrcode.png'
    qr_img.save(bio, 'PNG')
    bio.seek(0)
    await update.message.reply_photo(
        photo=bio,
        caption=(f"Please send USDT (TRC-20) to the following address:\n\n`{USDT_TRC20_ADDRESS}`\n\nAfter sending, please reply with the exact amount you sent."),
        parse_mode='Markdown'
    )
    return AWAIT_AMOUNT

async def received_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    try:
        amount = float(update.message.text)
        if amount <= 0: raise ValueError("Amount must be positive.")
        context.user_data['deposit_amount'] = amount
        logger.info(f"User {user.id} entered deposit amount: {amount}")
        await update.message.reply_text("Thank you. Now, please reply with the transaction hash (TxID) for verification.")
        return AWAIT_TXN_HASH
    except ValueError:
        await update.message.reply_text("That doesn't look like a valid amount. Please enter a positive number (e.g., 10.5).")
        return AWAIT_AMOUNT

async def received_txn_hash(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    txn_hash = update.message.text
    amount = context.user_data.get('deposit_amount')
    logger.info(f"User {user.id} submitted deposit request with amount {amount} and hash {txn_hash}")
    deposit_id = database.create_deposit_request(user.id, amount, txn_hash)
    if deposit_id is None:
        await update.message.reply_text("There was an error processing your request. It's possible this transaction hash has already been used.")
        return ConversationHandler.END
    await update.message.reply_text("Your deposit request has been submitted and is now pending approval.")
    if ADMIN_USER_ID:
        admin_message = (f"New Deposit Request (ID: {deposit_id})\n\nUser: {user.full_name} (@{user.username}, ID: {user.id})\nAmount: `{amount}` USDT\nTxn Hash: `{txn_hash}`")
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("Approve", callback_data=f"approve_{deposit_id}"), InlineKeyboardButton("Reject", callback_data=f"reject_{deposit_id}")]])
        try:
            await context.bot.send_message(chat_id=ADMIN_USER_ID, text=admin_message, reply_markup=keyboard, parse_mode='Markdown')
        except Exception as e:
            logger.error(f"Failed to send deposit notification to admin: {e}")
    context.user_data.clear()
    return ConversationHandler.END

# --- RDP Order Conversation ---
async def order_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Starts the RDP order conversation."""
    await update.message.reply_text("Let's configure your Windows 10 Pro RDP. How much RAM (in GB) would you like? (e.g., 4)")
    return AWAIT_RAM

async def received_ram(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        ram = int(update.message.text)
        if ram <= 0: raise ValueError("RAM must be positive.")
        context.user_data['order_ram'] = ram
        await update.message.reply_text("Great. How many CPU cores would you like? (e.g., 2)")
        return AWAIT_CPU
    except (ValueError, TypeError):
        await update.message.reply_text("Please enter a valid whole number for RAM (e.g., 4).")
        return AWAIT_RAM

async def received_cpu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        cpu = int(update.message.text)
        if cpu <= 0: raise ValueError("CPU cores must be positive.")
        context.user_data['order_cpu'] = cpu
        await update.message.reply_text("Got it. How much high-speed SSD storage (in GB) would you like? (e.g., 50)")
        return AWAIT_STORAGE
    except (ValueError, TypeError):
        await update.message.reply_text("Please enter a valid whole number for CPU cores (e.g., 2).")
        return AWAIT_CPU

async def received_storage(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        storage = int(update.message.text)
        if storage <= 0: raise ValueError("Storage must be positive.")
        context.user_data['order_storage'] = storage
        await update.message.reply_text("Excellent. Finally, please specify a custom port number (e.g., 3389, or another from 1024-65535).")
        return AWAIT_PORT
    except (ValueError, TypeError):
        await update.message.reply_text("Please enter a valid whole number for storage (e.g., 50).")
        return AWAIT_STORAGE

async def received_port(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        port = int(update.message.text)
        if not (1024 <= port <= 65535): raise ValueError("Port out of range.")
        context.user_data['order_port'] = port

        # Calculate cost
        ram = context.user_data['order_ram']
        cpu = context.user_data['order_cpu']
        storage = context.user_data['order_storage']
        # Pricing: $5 base + $1/GB RAM + $2/core + $1/10GB SSD
        cost = 5 + (ram * 1) + (cpu * 2) + (storage / 10 * 1)
        context.user_data['order_cost'] = cost

        balance = database.get_user_balance(update.effective_user.id)

        summary = (
            f"--- Order Summary ---\n"
            f"Windows 10 Pro RDP\n"
            f"RAM: {ram} GB\n"
            f"CPU: {cpu} Cores\n"
            f"SSD: {storage} GB\n"
            f"Port: {port}\n\n"
            f"Total Cost: ${cost:.2f}\n"
            f"Your Balance: ${balance:.2f}\n\n"
            "Do you want to place this order?"
        )
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("Yes, Place Order", callback_data="confirm_order_yes"), InlineKeyboardButton("No, Cancel", callback_data="confirm_order_no")]])
        await update.message.reply_text(summary, reply_markup=keyboard)
        return CONFIRM_ORDER
    except (ValueError, TypeError):
        await update.message.reply_text("Please enter a valid port number (1024-65535).")
        return AWAIT_PORT

async def confirm_order_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    user = query.from_user

    if query.data == 'confirm_order_yes':
        cost = context.user_data['order_cost']
        balance = database.get_user_balance(user.id)

        if balance < cost:
            await query.edit_message_text("Your balance is insufficient to place this order. Please /deposit more funds.")
        else:
            # Deduct balance and create order
            database.update_user_balance(user.id, -cost) # Deduct cost
            order_id = database.create_order(
                telegram_id=user.id,
                ram=context.user_data['order_ram'],
                cpu=context.user_data['order_cpu'],
                storage=context.user_data['order_storage'],
                port=context.user_data['order_port'],
                cost=cost
            )
            await query.edit_message_text("✅ Order placed successfully! You will be notified once your RDP is ready.")
            logger.info(f"User {user.id} placed order {order_id}.")

            # Notify admin
            if ADMIN_USER_ID:
                admin_message = (
                    f"New RDP Order (ID: {order_id})\n\n"
                    f"User: {user.full_name} (@{user.username}, ID: {user.id})\n\n"
                    f"--- Specs ---\n"
                    f"RAM: {context.user_data['order_ram']} GB\n"
                    f"CPU: {context.user_data['order_cpu']} Cores\n"
                    f"SSD: {context.user_data['order_storage']} GB\n"
                    f"Port: {context.user_data['order_port']}\n\n"
                    f"Cost: ${cost:.2f}"
                )
                await context.bot.send_message(chat_id=ADMIN_USER_ID, text=admin_message)
    else:
        await query.edit_message_text("Order cancelled.")

    context.user_data.clear()
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancels and ends the conversation."""
    user = update.effective_user
    logger.info(f"User {user.id} canceled a conversation.")
    await update.message.reply_text('Operation cancelled.')
    context.user_data.clear()
    return ConversationHandler.END

async def handle_deposit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    admin_id = int(ADMIN_USER_ID)
    if query.from_user.id != admin_id:
        await query.answer("This action is for admins only.", show_alert=True)
        return
    action, deposit_id_str = query.data.split('_')
    deposit_id = int(deposit_id_str)
    deposit = database.get_deposit_details(deposit_id)
    if not deposit:
        await query.edit_message_text(text=f"Error: Deposit ID {deposit_id} not found.")
        return
    if deposit['status'] != 'pending':
        await query.edit_message_text(text=f"This deposit has already been processed (Status: {deposit['status']}).")
        return
    user_id, telegram_id, amount = deposit['user_id'], deposit['telegram_id'], deposit['amount']
    original_message = query.message.text
    if action == 'approve':
        database.update_user_balance(user_id, amount)
        database.update_deposit_status(deposit_id, 'approved')
        await query.edit_message_text(text=original_message + "\n\n✅ Approved")
        await context.bot.send_message(chat_id=telegram_id, text=f"Your deposit of {amount} USDT has been approved.")
        logger.info(f"Admin approved deposit {deposit_id} for user {telegram_id}.")
    elif action == 'reject':
        database.update_deposit_status(deposit_id, 'rejected')
        await query.edit_message_text(text=original_message + "\n\n❌ Rejected")
        await context.bot.send_message(chat_id=telegram_id, text=f"Your deposit of {amount} USDT has been rejected.")
        logger.info(f"Admin rejected deposit {deposit_id} for user {telegram_id}.")

def main() -> None:
    """Start the bot."""
    database.setup_database()

    if not TELEGRAM_BOT_TOKEN or not ADMIN_USER_ID:
        logger.error("TELEGRAM_BOT_TOKEN or ADMIN_USER_ID not found in .env file!")
        return

    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    # Deposit conversation handler
    deposit_conv_handler = ConversationHandler(
        entry_points=[CommandHandler('deposit', deposit)],
        states={
            AWAIT_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, received_amount)],
            AWAIT_TXN_HASH: [MessageHandler(filters.TEXT & ~filters.COMMAND, received_txn_hash)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    # Order conversation handler
    order_conv_handler = ConversationHandler(
        entry_points=[CommandHandler('order', order_start)],
        states={
            AWAIT_RAM: [MessageHandler(filters.TEXT & ~filters.COMMAND, received_ram)],
            AWAIT_CPU: [MessageHandler(filters.TEXT & ~filters.COMMAND, received_cpu)],
            AWAIT_STORAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, received_storage)],
            AWAIT_PORT: [MessageHandler(filters.TEXT & ~filters.COMMAND, received_port)],
            CONFIRM_ORDER: [CallbackQueryHandler(confirm_order_callback, pattern='^confirm_order_.*')]
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("balance", balance))
    application.add_handler(deposit_conv_handler)
    application.add_handler(order_conv_handler)
    application.add_handler(CallbackQueryHandler(handle_deposit_callback, pattern='^(approve|reject)_'))

    logger.info("Bot is starting...")
    application.run_polling()

if __name__ == '__main__':
    main()

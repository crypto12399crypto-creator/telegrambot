import sqlite3
import logging

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

DB_FILE = "rdp_bot.db"

def get_db_connection():
    """Creates a database connection."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def setup_database():
    """Sets up the database tables if they don't exist."""
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Create users table
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_id INTEGER UNIQUE NOT NULL,
            balance REAL NOT NULL DEFAULT 0.0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        logger.info("Table 'users' is ready.")

        # Create orders table
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            ram INTEGER NOT NULL,
            cpu INTEGER NOT NULL,
            storage INTEGER NOT NULL,
            port INTEGER,
            cost REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """)
        logger.info("Table 'orders' is ready.")

        # Create deposits table
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            txn_hash TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """)
        logger.info("Table 'deposits' is ready.")

        conn.commit()
    except sqlite3.Error as e:
        logger.error(f"Database error: {e}")
    finally:
        conn.close()

def add_user(telegram_id: int):
    """Adds a new user to the database if they don't already exist."""
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("SELECT id FROM users WHERE telegram_id = ?", (telegram_id,))
        user = cursor.fetchone()

        if user is None:
            cursor.execute("INSERT INTO users (telegram_id) VALUES (?)", (telegram_id,))
            conn.commit()
            logger.info(f"New user with telegram_id {telegram_id} has been added.")
            return True
        else:
            logger.info(f"User with telegram_id {telegram_id} already exists.")
            return False
    except sqlite3.Error as e:
        logger.error(f"Failed to add user {telegram_id}. Error: {e}")
        return False
    finally:
        conn.close()

def get_user_balance(telegram_id: int) -> float | None:
    """Gets the balance of a user by their telegram_id."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT balance FROM users WHERE telegram_id = ?", (telegram_id,))
        result = cursor.fetchone()
        return result['balance'] if result else 0.0
    except sqlite3.Error as e:
        logger.error(f"Failed to get balance for user {telegram_id}. Error: {e}")
        return None
    finally:
        conn.close()

def create_order(telegram_id: int, ram: int, cpu: int, storage: int, port: int, cost: float) -> int | None:
    """Creates a new order in the database."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM users WHERE telegram_id = ?", (telegram_id,))
        user_row = cursor.fetchone()
        if not user_row:
            logger.error(f"Attempted to create order for non-existent telegram_id {telegram_id}")
            return None
        user_id = user_row['id']

        cursor.execute(
            "INSERT INTO orders (user_id, ram, cpu, storage, port, cost) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, ram, cpu, storage, port, cost)
        )
        conn.commit()
        order_id = cursor.lastrowid
        logger.info(f"Created new order {order_id} for user {telegram_id}.")
        return order_id
    except sqlite3.Error as e:
        logger.error(f"Failed to create order for user {telegram_id}. Error: {e}")
        return None
    finally:
        conn.close()

def create_deposit_request(telegram_id: int, amount: float, txn_hash: str) -> int | None:
    """Creates a new deposit request and returns the deposit ID."""
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # First, get the internal user ID from the telegram_id
        cursor.execute("SELECT id FROM users WHERE telegram_id = ?", (telegram_id,))
        user_row = cursor.fetchone()
        if not user_row:
            logger.error(f"Attempted to create deposit for non-existent telegram_id {telegram_id}")
            return None
        user_id = user_row['id']

        # Insert the new deposit request
        cursor.execute(
            "INSERT INTO deposits (user_id, amount, txn_hash) VALUES (?, ?, ?)",
            (user_id, amount, txn_hash)
        )
        conn.commit()
        deposit_id = cursor.lastrowid
        logger.info(f"Created new deposit request with ID {deposit_id} for user {telegram_id}.")
        return deposit_id
    except sqlite3.IntegrityError:
        logger.warning(f"Deposit request with transaction hash {txn_hash} already exists.")
        return None
    except sqlite3.Error as e:
        logger.error(f"Failed to create deposit request for user {telegram_id}. Error: {e}")
        return None
    finally:
        conn.close()

def get_deposit_details(deposit_id: int):
    """Fetches details of a specific deposit."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT d.user_id, d.amount, d.status, u.telegram_id FROM deposits d JOIN users u ON d.user_id = u.id WHERE d.id = ?",
            (deposit_id,)
        )
        return cursor.fetchone()
    except sqlite3.Error as e:
        logger.error(f"Failed to get deposit details for ID {deposit_id}. Error: {e}")
        return None
    finally:
        conn.close()

def update_deposit_status(deposit_id: int, status: str):
    """Updates the status of a deposit."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE deposits SET status = ? WHERE id = ?", (status, deposit_id))
        conn.commit()
        return True
    except sqlite3.Error as e:
        logger.error(f"Failed to update status for deposit ID {deposit_id}. Error: {e}")
        return False
    finally:
        conn.close()

def update_user_balance(user_id: int, amount_to_add: float):
    """Updates a user's balance by adding a certain amount."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Using user_id (internal PK), not telegram_id
        cursor.execute("UPDATE users SET balance = balance + ? WHERE id = ?", (amount_to_add, user_id))
        conn.commit()
        return True
    except sqlite3.Error as e:
        logger.error(f"Failed to update balance for user ID {user_id}. Error: {e}")
        return False
    finally:
        conn.close()

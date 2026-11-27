import sqlite3
import os

def migrate():
    db_path = os.path.join(os.path.dirname(__file__), 'instance', 'photo_verification.db')
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    try:
        cursor.execute("ALTER TABLE user ADD COLUMN country VARCHAR(50) DEFAULT 'IN'")
        print("Added country column to user")
    except sqlite3.OperationalError as e:
        print("country:", e)

    try:
        cursor.execute("ALTER TABLE user ADD COLUMN gender VARCHAR(20) DEFAULT 'Male'")
        print("Added gender column to user")
    except sqlite3.OperationalError as e:
        print("gender:", e)

    try:
        cursor.execute("ALTER TABLE user ADD COLUMN ethnicity VARCHAR(50) DEFAULT 'south_asian'")
        print("Added ethnicity column to user")
    except sqlite3.OperationalError as e:
        print("ethnicity:", e)
        
    try:
        cursor.execute("ALTER TABLE photo ADD COLUMN custom_filename VARCHAR(255)")
        print("Added custom_filename column to photo")
    except sqlite3.OperationalError as e:
        print("custom_filename:", e)
        
    try:
        cursor.execute("ALTER TABLE admin_user ADD COLUMN name VARCHAR(100)")
        print("Added name column to admin_user")
    except sqlite3.OperationalError as e:
        print("admin name:", e)

    try:
        cursor.execute("ALTER TABLE admin_user ADD COLUMN role VARCHAR(20) DEFAULT 'admin'")
        print("Added role column to admin_user")
    except sqlite3.OperationalError as e:
        print("admin role:", e)


    try:
        cursor.execute("ALTER TABLE user ADD COLUMN referral_by VARCHAR(100)")
        print("Added referral_by column to user")
    except sqlite3.OperationalError as e:
        print("referral_by:", e)

    # Optimization indexes
    indexes = [
        ("idx_user_created_at_desc", "CREATE INDEX IF NOT EXISTS idx_user_created_at_desc ON user(created_at DESC)"),
        ("idx_user_is_approved", "CREATE INDEX IF NOT EXISTS idx_user_is_approved ON user(is_approved)"),
        ("idx_user_referral_by", "CREATE INDEX IF NOT EXISTS idx_user_referral_by ON user(referral_by)"),
        ("idx_user_name", "CREATE INDEX IF NOT EXISTS idx_user_name ON user(name)"),
        ("idx_user_mobile_no", "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_mobile_no ON user(mobile_no)"),
        ("idx_photo_user_id", "CREATE INDEX IF NOT EXISTS idx_photo_user_id ON photo(user_id)"),
        ("idx_photo_user_type", "CREATE INDEX IF NOT EXISTS idx_photo_user_type ON photo(user_id, photo_type)"),
        ("idx_photo_user_type_valid", "CREATE INDEX IF NOT EXISTS idx_photo_user_type_valid ON photo(user_id, photo_type, is_valid)"),
        ("idx_photo_type", "CREATE INDEX IF NOT EXISTS idx_photo_type ON photo(photo_type)"),
        ("idx_example_photo_category", "CREATE INDEX IF NOT EXISTS idx_example_photo_category ON example_photo(category)")
    ]
    for name, sql in indexes:
        try:
            cursor.execute(sql)
            print(f"Ensured index {name}")
        except Exception as e:
            print(f"Index {name}: {e}")
        
    conn.commit()
    conn.close()
    print("Migration complete.")

if __name__ == '__main__':
    migrate()

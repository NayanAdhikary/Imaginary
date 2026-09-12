import sqlite3

def migrate():
    conn = sqlite3.connect('instance/photo_verification.db')
    cursor = conn.cursor()
    
    try:
        cursor.execute("ALTER TABLE user ADD COLUMN country VARCHAR(50) DEFAULT 'IN'")
        print("Added country column to user")
    except sqlite3.OperationalError as e:
        print("country:", e)

    try:
        cursor.execute("ALTER TABLE user ADD COLUMN gender VARCHAR(20) DEFAULT 'MALE'")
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
        cursor.execute("ALTER TABLE user ADD COLUMN referral_by VARCHAR(100)")
        print("Added referral_by column to user")
    except sqlite3.OperationalError as e:
        print("referral_by:", e)
        
    conn.commit()
    conn.close()
    print("Migration complete.")

if __name__ == '__main__':
    migrate()

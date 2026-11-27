import paramiko
from werkzeug.security import generate_password_hash

host = "82.112.231.207"
username = "root"
password = "Frinksyn1234"

LIVE_DB = "/var/www/imaginary/backend/instance/photo_verification.db"

fix_script = f"""
import sqlite3
import sys
sys.path.insert(0, '/var/www/imaginary/backend')
from werkzeug.security import generate_password_hash, check_password_hash

db = '{LIVE_DB}'
new_hash = generate_password_hash('FrinksynAdmin123')

conn = sqlite3.connect(db)
cur = conn.cursor()

# Show all users before
print("=== Before update ===")
cur.execute("SELECT id, username, is_master, substr(password_hash,1,40) FROM admin_user")
for row in cur.fetchall():
    print(row)

# Update master_admin password
cur.execute("UPDATE admin_user SET password_hash = ? WHERE username = 'master_admin'", (new_hash,))
conn.commit()
rows_updated = cur.rowcount

# Verify
print(f"\\n=== Updated {{rows_updated}} row(s) ===")
cur.execute("SELECT username, password_hash FROM admin_user WHERE username = 'master_admin'")
uname, phash = cur.fetchone()
print(f"master_admin FrinksynAdmin123 matches: {{check_password_hash(phash, 'FrinksynAdmin123')}}")
print(f"master_admin admin123 matches:        {{check_password_hash(phash, 'admin123')}}")
print(f"master_admin master123 matches:       {{check_password_hash(phash, 'master123')}}")

conn.close()
"""

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(host, username=username, password=password)

sftp = ssh.open_sftp()
with sftp.open('/tmp/fix_live_db.py', 'w') as f:
    f.write(fix_script)
sftp.close()
print("Script uploaded to server.")

stdin, stdout, stderr = ssh.exec_command(
    "/var/www/imaginary/backend/venv/bin/python3 /tmp/fix_live_db.py"
)
stdout.channel.recv_exit_status()
out = stdout.read().decode().strip()
err = stderr.read().decode().strip()
print("OUTPUT:", out)
if err:
    print("STDERR:", err)

# Cleanup
ssh.exec_command("rm /tmp/fix_live_db.py")
ssh.close()

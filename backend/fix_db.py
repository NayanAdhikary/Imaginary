import sqlite3
import json
import os

db_path = 'instance/photo_verification.db'
if not os.path.exists(db_path):
    print('DB not found at', db_path)
    exit(1)

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

cursor.execute("SELECT id, validation_results, photo_type FROM photo WHERE photo_type IN ('present', 'post_a', 'post_b')")
rows = cursor.fetchall()
updated = 0
for row in rows:
    photo_id, val_res_str, photo_type = row
    if val_res_str:
        val = json.loads(val_res_str)
        if 'rejection_reasons' in val:
            original_reasons = val['rejection_reasons']
            new_reasons = [r for r in original_reasons if 'Duplicate date' not in r]
            
            if len(original_reasons) != len(new_reasons):
                val['rejection_reasons'] = new_reasons
                
                if photo_type in ['post_a', 'post_b']:
                    val['is_valid'] = True
                    is_valid = 1
                else:
                    if len(new_reasons) == 0:
                        val['is_valid'] = True
                        is_valid = 1
                    else:
                        is_valid = 1 if val.get('is_valid', False) else 0
                        
                cursor.execute('UPDATE photo SET validation_results = ?, is_valid = ? WHERE id = ?', (json.dumps(val), is_valid, photo_id))
                updated += 1

conn.commit()
conn.close()
print(f'Updated {updated} photos to remove duplicate date errors.')

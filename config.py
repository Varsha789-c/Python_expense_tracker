import os
class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'replace-this-with-a-secure-key')
    MYSQL_HOST = os.environ.get('MYSQL_HOST', 'localhost')
    MYSQL_USER = os.environ.get('MYSQL_USER', 'root')
    MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD', 'yourpassword')
    MYSQL_DB = os.environ.get('MYSQL_DB', 'expense_tracker')
    MYSQL_CURSORCLASS = 'DictCursor'

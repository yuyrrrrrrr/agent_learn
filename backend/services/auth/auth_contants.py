login_sql: str = '''
 select id, username, email,password_hash, role, tenant_id from users where username=:val or email=:val limit 1
'''

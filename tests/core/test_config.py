from backend.services.config import get_settings

if __name__ == '__main__':
    print(get_settings().db_host)
    print(get_settings().db_user)
    print(get_settings().db_password)
    print(get_settings().database_url)
    print(id(get_settings()) == id(get_settings()))

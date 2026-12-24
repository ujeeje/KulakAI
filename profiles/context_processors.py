def kulakai_shell(request):
    """Navigasi 5 modul utama KulakAI."""
    path = request.path

    if path.startswith("/menu"):
        active_nav = "menu"
    elif path.startswith("/suppliers"):
        active_nav = "suppliers"
    elif path.startswith("/finance"):
        active_nav = "finance"
    elif path.startswith("/profiles"):
        active_nav = "profiles"
    else:
        active_nav = "procurement"

    nav_items = [
        {"key": "procurement", "icon": "procurement", "label": "Pengadaan", "url": "/procurement/"},
        {"key": "menu", "icon": "menu", "label": "Penyusunan Menu", "url": "/menu/"},
        {"key": "suppliers", "icon": "suppliers", "label": "Daftar Pemasok", "url": "/suppliers/"},
        {"key": "finance", "icon": "finance", "label": "Keuangan", "url": "/finance/"},
        {"key": "profiles", "icon": "profiles", "label": "Profil", "url": "/profiles/"},
    ]

    return {
        "nav_items": nav_items,
        "active_nav": active_nav,
    }

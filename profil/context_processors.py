def kulakai_shell(request):
    """Navigasi 5 modul utama KulakAI."""
    path = request.path

    if path.startswith("/menu"):
        active_nav = "menu"
    elif path.startswith("/pemasok"):
        active_nav = "pemasok"
    elif path.startswith("/keuangan"):
        active_nav = "keuangan"
    elif path.startswith("/profil"):
        active_nav = "profil"
    else:
        active_nav = "pengadaan"

    nav_items = [
        {"key": "pengadaan", "icon": "pengadaan", "label": "Pengadaan", "url": "/pengadaan/"},
        {"key": "menu", "icon": "menu", "label": "Penyusunan Menu", "url": "/menu/"},
        {"key": "pemasok", "icon": "pemasok", "label": "Daftar Pemasok", "url": "/pemasok/"},
        {"key": "keuangan", "icon": "keuangan", "label": "Keuangan", "url": "/keuangan/"},
        {"key": "profil", "icon": "profil", "label": "Profil", "url": "/profil/"},
    ]

    return {
        "nav_items": nav_items,
        "active_nav": active_nav,
    }

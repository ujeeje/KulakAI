from django.shortcuts import render


def index(request):
    return render(request, "menu/index.html", {"page_title": "Penyusunan Menu"})

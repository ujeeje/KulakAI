from django.shortcuts import render


def index(request):
    return render(request, "profil/index.html", {"page_title": "Profil"})
